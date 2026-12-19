import numpy as np, pandas as pd
from history import Book, PathRun, ERAS, RULES, ETFS, PAIRS, paired, save, risk
from metrics import holm
from guards import manifest, Path


def group(x):
    t = x.removeprefix("W:").replace("_", "-")
    return (
        {"GOOGL": "GOOG", "BRK-A": "BRK-B", "FOX": "FOXA", "DISCK": "DISCA", "NWS": "NWSA"}.get(t, t)
        if x != "W:DD"
        else "DuPont-old"
    )


def main():
    if manifest() != Path("INPUTS-SHA256").read_text():
        raise ValueError("input mismatch")
    m = Book()
    metrics = []
    tests = []
    taxes = []
    ages = []
    excluding = []
    top = []
    identity = []
    drop = []
    disaster = []
    firms = np.array([group(x) for x in m.codes])
    for book in ["I", "V"]:
        initial = min(m.plans[book]["full"])
        starts = sorted({max(initial, m.p[k].first_valid_index()) for k in ETFS})
        for t in starts:
            run = PathRun(m, book, t)
            tag = dict(book=book, start=t, scope="history" if t == initial else ("SPMO" if t == starts[-1] else "QQQ"))
            records = {}
            att = {}
            stress = {}
            alts = [k for k in ETFS if m.p[k].first_valid_index() <= t]
            for name in RULES + alts:
                key = dict(**tag, rule=name)
                owner = book if name in RULES else name
                stats, lr, c, tax = run.run(owner, name, taxes=True)
                records[name] = lr
                if name in RULES:
                    loss, sr, _, _ = run.run(owner, name, loss=True)
                    stats["loss_multiple"] = loss["net"]
                    stress[name] = sr
                    att[name] = pd.Series(c, index=firms).groupby(level=0).sum().sort_values(ascending=False)
                    z = att[name]
                    top.append(
                        dict(
                            **key,
                            leaders="|".join(z.index[:3]),
                            top1=z.iloc[0],
                            top3=z.iloc[:3].sum(),
                            gross_profit=c.sum(),
                        )
                    )
                else:
                    stats["peak_stock"] = stats["unknown_sector"] = stats["sector_lower"] = None
                    stress[name] = lr
                metrics.append({**key, **stats})
                for q in tax:
                    taxes.append(dict(**key, **q))
            partial = t != m.me.loc[t.to_period("M")]
            pairs = (
                PAIRS
                + [("eligible", "full"), ("score1", "eligible")]
                + [(k, e) for e in alts for k in ("score1", "limit1", "eligible", "full")]
            )
            subs = []
            for a, b in pairs:
                key = dict(**tag, left=a, right=b)
                rec = dict(**key, **paired(records[a], records[b], partial))
                tests.append(rec)
                if (a, b) in PAIRS[1:]:
                    subs.append(rec)
                base = records[a][:, 1] - records[b][:, 1]
                bad = stress[a][:, 1] - stress[b][:, 1]
                disaster.append(dict(**key, log=base.sum(), stress_log=bad.sum(), flip=base.sum() * bad.sum() < 0))
                if t == initial:
                    for lo, hi in ERAS:
                        year = run.month[1:].year
                        mask = (year >= lo) & (year <= hi)
                        n = mask.sum()
                        row = dict(**key, era=f"{lo}-{hi}", n=n)
                        if n:
                            x = records[a][mask, 1]
                            y = records[b][mask, 1]
                            row.update(
                                start_month=run.month[1:][mask][0],
                                end_month=run.month[1:][mask][-1],
                                left_multiple=np.exp(x.sum()),
                                right_multiple=np.exp(y.sum()),
                                net_log_pa=base[mask].mean() * 12,
                                stress_log_pa=bad[mask].mean() * 12,
                                left_mdd=risk(x)["mdd"],
                                right_mdd=risk(y)["mdd"],
                            )
                            excluding.append(
                                dict(
                                    **key,
                                    omitted=row["era"],
                                    months=(~mask).sum(),
                                    retained_log_sum=base[~mask].sum(),
                                    retained_log_mean_pa=base[~mask].mean() * 12,
                                )
                            )
                        ages.append(row)
            holm(subs)
            for j, cost in enumerate(["gross", "net", "double"]):
                v = {k: y[:, j].sum() for k, y in records.items()}
                a = v["cap0"] - v["eligible"]
                b = v["cap1"] - v["cap0"]
                c = v["score1"] - v["cap1"]
                d = v["score1"] - v["limit1"]
                e = v["limit1"] - v["eligible"]
                assert abs(a + b + c - d - e) < 1e-11
                rec = dict(**tag, cost=cost, selection=a, retention=b, score=c, uncap=d, limit_vs_eligible=e)
                if "SPMO" in v:
                    err = v["limit1"] - v["SPMO"]
                    gap = v["score1"] - v["SPMO"]
                    assert abs(gap - d - err) < 1e-11
                    rec.update(replication=err, total_gap=gap)
                identity.append(rec)
            for left, right in [("score1", "limit1"), ("cap0", "eligible"), ("score1", "eligible")]:
                for n in [1, 3]:
                    leaders = att[left].index[:n]
                    omit = np.flatnonzero(np.isin(firms, leaders))
                    a, b = [run.run(book, k, drop=omit)[0]["net"] for k in [left, right]]
                    drop.append(
                        dict(
                            **tag,
                            left=left,
                            right=right,
                            drop=n,
                            names="|".join(leaders),
                            left_wealth=a,
                            right_wealth=b,
                            log_diff=np.log(a / b),
                        )
                    )
            print(book, t, len(records), flush=True)
    for name, a in [
        ("performance", metrics),
        ("tests", tests),
        ("tax", taxes),
        ("eras", ages),
        ("leave_era", excluding),
        ("leaders", top),
        ("identity", identity),
        ("exclude", drop),
        ("stress", disaster),
    ]:
        save(name, a)


if __name__ == "__main__":
    main()
