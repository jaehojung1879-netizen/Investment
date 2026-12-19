from engine import Market, Period, normalize
from metrics import save, compare, holm
import numpy as np, pandas as pd


def score(m, w, ref):
    end = ref - pd.offsets.MonthEnd(1)

    def price(t):
        return m.p.loc[t - pd.Timedelta(days=10) : t].ffill().iloc[-1]

    last = price(end)
    raw = np.full(len(w), np.nan)
    for months in (12, 9):
        t = end - pd.offsets.MonthEnd(months)
        first = price(t)
        px = m.p.loc[t:end]
        daily = px.pct_change(fill_method=None)
        valid = (daily.count() >= 150) & (m.p.loc[: ref - pd.offsets.MonthEnd(10)].count() > 0) & (w > 0)
        a = ((last / first - 1) / daily.std()).where(valid).values
        raw = np.where(np.isnan(raw), a, raw)
    z = np.clip((raw - np.nanmean(raw)) / np.nanstd(raw), -3, 3)
    s = np.where(z > 0, 1 + z, 1 / (1 - np.minimum(z, 0)))
    return np.where(np.isfinite(s), s, 0)


def select(s, prev, buffer):
    ix = np.flatnonzero(s > 0)
    order = ix[np.argsort(-s[ix], kind="stable")]
    n = int(len(ix) * 0.2 + 0.5)
    if buffer:
        lo, hi = int(0.8 * n + 0.5), int(1.2 * n + 0.5)
        mid = order[lo:hi]
        order = np.r_[order[:lo], mid[prev[mid]], mid[~prev[mid]]]
    return np.isin(np.arange(len(s)), order[:n])


def cap(raw, base, groups):
    limit = 3 * base

    def f(q):
        w = np.minimum(raw * q, limit)
        for ix in groups:
            total = w[ix].sum()
            if total > 0.09:
                w[ix] *= 0.09 / total
        return w

    lo = 0
    hi = 1e5
    if f(hi).sum() < 1 - 1e-10:
        return None
    for _ in range(42):
        mid = (hi + lo) / 2
        if f(mid).sum() < 1:
            lo = mid
        else:
            hi = mid
    return normalize(f(hi))


def bounds(raw, base, companies):
    ix = np.flatnonzero(base)
    if companies is None:
        return cap(raw, base, [[j] for j in ix])
    g = {}
    for j in ix:
        g.setdefault(companies[j], []).append(j)
    return cap(raw, base, list(g.values()))


def controls(m, w, mask, s, a, rng):
    eligible = np.flatnonzero(s > 0)
    rank = eligible[np.argsort(w[eligible])]
    strata = {}
    for j, i in enumerate(rank):
        strata.setdefault((a[i], int(5 * j / len(rank))), []).append(i)
    X = np.zeros((1000, len(w)), dtype=bool)
    for v in strata.values():
        count = mask[v].sum()
        if not count:
            continue
        picks = np.array(v)[rng.random((1000, len(v))).argsort(axis=1)[:, :count]]
        X[np.arange(1000)[:, None], picks] = True
    return X


def main(m):
    rng = np.random.default_rng(292)
    a = pd.read_csv("gics").set_index("Symbol")["GICS Sector"].to_dict()
    sector = np.array([a.get(x.replace("-", "."), "unknown") for x in m.codes])
    companies = np.array([{"GOOGL": "GOOG", "NWSA": "NWS", "FOXA": "FOX"}.get(x, x) for x in m.codes])
    sensitivity = []
    annual = []
    records = []
    paired = []
    diagnostic = []
    delta = []
    rr = []
    leaders = []
    for k in ["IVV", "QQQM"]:
        info = {}
        for yr in range(2020, 2027):
            for mo in (3, 9):
                start = pd.Timestamp(yr, mo, 1)
                ref = start - pd.Timedelta(days=1)
                row = m.latest(k, ref, 1)
                if row is None:
                    continue
                third = start + pd.Timedelta(days=14 + (4 - start.weekday()) % 7)
                d = m.days[m.days <= third][-1]
                info[d] = (row, score(m, row[2], ref))
        dates = list(info)
        end = m.days[-1]
        p = Period(m, dates[0], end, dates)
        common = {"cap": {}, "equal": {}}
        strategies = {}
        prev = np.zeros(len(m.codes), bool)
        for j, (d, ((obs, pub, w), s)) in enumerate(info.items()):
            idx = p.dt.get_loc(d)
            u = dates[j + 1] if j + 1 < len(dates) else end
            r = m.total.loc[u].values / m.total.loc[d].values - 1
            common["cap"][idx] = normalize(w * (s > 0))
            common["equal"][idx] = normalize(1.0 * (s > 0))
            choices = {"all_cap": w, "all_equal": normalize((w > 0) * 1.0)}
            for buf in [0, 1]:
                mask = select(s, prev, buf)
                if buf:
                    prev = mask
                base = normalize(w * mask)
                raw = normalize(base * s)
                capped = bounds(raw, base, companies if d >= pd.Timestamp("2026-09-18") else None)
                for name, x in [("cap", base), ("equal", normalize(mask * 1.0)), ("score", raw), ("limit", capped)]:
                    if x is not None:
                        choices[name + str(buf)] = x
                q = dict(
                    fund=k,
                    trade=d.date(),
                    source=obs.date(),
                    available=pub.date(),
                    end=u.date(),
                    buffer=buf,
                    n=(w > 0).sum(),
                    usable=(s > 0).sum(),
                    picked=mask.sum(),
                    unscored_weight=w[s == 0].sum(),
                    unknown_industry=(mask & (sector == "unknown")).sum(),
                    cap_feasible=capped is not None,
                )
                if k == "IVV":
                    real = next((z for z in m.books["SPMO"] if d < z[0] < u), None)
                    if real:
                        v = real[2]
                        q.update(real_date=real[0].date(), real_n=(v > 0).sum(), common=(mask & (v > 0)).sum())
                        if capped is not None:
                            drift = normalize(capped * m.total.loc[real[0]].values / m.total.loc[d].values)
                            q.update(active_share=0.5 * abs(drift - v).sum(), gap_to_spmo=capped @ r - r[m.num["SPMO"]])
                diagnostic.append(q)
                if not buf:
                    X = controls(m, w, mask, s, sector, rng)
                    for label, b in [("equal", np.ones(len(w))), ("cap", w)]:
                        actual = normalize(b * mask) @ r
                        random = (X @ (b * r)) / (X @ b)
                        rr.append(
                            dict(
                                fund=k,
                                start=d.date(),
                                end=u.date(),
                                scheme=label,
                                actual=actual,
                                mean=random.mean(),
                                lo=np.quantile(random, 0.025),
                                hi=np.quantile(random, 0.975),
                                overlap=((X @ mask.astype(float)) / mask.sum()).mean(),
                                excess=actual - random.mean(),
                            )
                        )
            for name, y in choices.items():
                strategies.setdefault(name, {})[idx] = y
        table = {}
        for name, z in strategies.items():
            if len(z) != len(dates):
                continue
            rec, r, c = p.run(z, tax=True)
            rec["loss_at_first_gap"] = p.run(z, stress=True)[0]["net"]
            c[m.num["GOOGL"]] += c[m.num["GOOG"]]
            c[m.num["GOOG"]] = 0
            ix = c.argsort()[::-1][:3]
            for n in [1, 3]:
                drop = list(ix[:n])
                if m.num["GOOGL"] in drop:
                    drop.append(m.num["GOOG"])
                rec[f"drop{n}"] = p.run(z, drop=drop)[0]["net"]
                if name in ("cap0", "cap1", "equal0", "equal1"):
                    lab = name[:-1]
                    other = common[lab]
                    sensitivity.append(
                        dict(
                            fund=k,
                            rule=name,
                            n=n,
                            eligible_all=p.run(other)[0]["net"],
                            eligible_drop=p.run(other, drop=drop)[0]["net"],
                            selected=rec["net"],
                            selected_drop=rec[f"drop{n}"],
                        )
                    )
            for year in np.unique(p.dates[1:].year):
                mask = p.dates[1:].year == year
                annual.append(
                    dict(
                        fund=k,
                        rule=name,
                        year=year,
                        months=mask.sum(),
                        net=(1 + r[mask]).prod(),
                        **{b: (1 + v[mask]).prod() for b, v in p.bench.items()},
                    )
                )
            leaders.append(
                dict(fund=k, rule=name, companies="|".join(m.codes[ix]), first_pl=c[ix[0]], three_pl=c[ix].sum())
            )
            records.append(dict(fund=k, start=dates[0].date(), end=end.date(), rule=name, **rec))
            table[name] = rec
            for b, v in p.bench.items():
                paired.append(dict(fund=k, rule=name, bench=b, **compare(r, v)))
        for cost in ["gross", "net", "double", "lump_krw1", "dca_krw1"]:
            for suf in ["0", "1"]:
                V = {n: v[cost] for n, v in table.items()}
                ca = V["cap" + suf] - V["all_cap"]
                eq = V["equal" + suf] - V["all_equal"]
                delta.append(
                    dict(
                        fund=k,
                        cost=cost,
                        buffer=suf,
                        cap=ca,
                        equal=eq,
                        interaction=ca - eq,
                        score=V["score" + suf] - V["cap" + suf],
                        limit=V.get("limit" + suf, np.nan) - V["score" + suf],
                    )
                )
        # ETF alternatives on exactly the same dates and cash-flow calendar
        for b in p.bench:
            y = np.zeros(len(m.codes))
            y[m.num[b]] = 1
            rec, r, _ = p.run({0: y}, "A")
            from engine import taxable

            for mult in [1, 2]:
                for dca in [False, True]:
                    tag = "dca" if dca else "lump"
                    rec[f"{tag}_krw{mult}"], rec[f"{tag}_irr{mult}"] = taxable(
                        m, p.dt, p.g, p.inc, {0: y}, 0.0003 * mult, dca, p.dates, spread=0.001 * mult
                    )
            from metrics import risk

            rec.update(risk(p.bench[b]), net=rec["gross"] * 0.9997 / 1.0003, double=rec["gross"] * 0.9994 / 1.0006)
            records.append(dict(fund=k, start=dates[0].date(), end=end.date(), rule=b, **rec))
    holm(paired)
    for key, rows in [
        ("sensitivity", sensitivity),
        ("annual", annual),
        ("signals", records),
        ("cross", delta),
        ("signal_paired", paired),
        ("signal_check", diagnostic),
        ("matched", rr),
        ("signal_leaders", leaders),
    ]:
        save(key, rows)


if __name__ == "__main__":
    main(Market())
