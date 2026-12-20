import numpy as np
import pandas as pd
from panel import D, E, K, datestr, ends, mom, px, q, select, tr, write
from functools import lru_cache

G = pd.read_pickle("G.pkl")
pairs = pd.read_csv(D / "matched_pairs.csv")
flags = pd.read_csv("435/results/tables/states_flags_realtime.csv", index_col=0)
st = pd.read_csv("435/results/tables/states_realtime.csv", index_col=0)
fee = 0.0008
F = (1 - fee) ** 2


@lru_cache(None)
def names(i, r, k=5, omit=()):
    if r == "M":
        return tuple(pairs[pairs.i == i].peer)
    return tuple(select(G[i], r, k, omit).index)


@lru_cache(None)
def mult(i, j):
    return (tr.loc[E[j]] / tr.loc[E[i]]).to_dict()


def equal(i, j, r, k=5, omit=(), cap=False):
    t = names(i, r, k, omit)
    if len(t) != k:
        return np.nan
    return (
        np.average(
            [mult(i, j)[u] for u in t],
            weights=G[i].loc[list(t), "cap"] if cap else None,
        )
        * F
        - 1
    )


exits = []


def path(i, r, reset):
    b = {t: 0.2 * (1 - fee) for t in names(i, r)}
    for j in range(i + 1, i + 5):
        b = {t: a * mult(j - 1, j)[t] for t, a in b.items()}
        if j == i + 4:
            break
        target = names(j, r)
        new = sorted(set(target) - set(b))
        old = sorted(set(b) - set(target))
        if reset:
            v = sum(b.values())
            n = v
            for _ in range(8):
                sales = sum(
                    max(0, x - (n / 5 if t in target else 0)) for t, x in b.items()
                )
                n = v - sales * (1 - F)
            b = {t: n / 5 for t in target}
        elif old:
            cash = sum(b[t] for t in old)
            for t in old:
                exits.append(
                    dict(
                        rule=r,
                        origin=q[i],
                        decision=q[j],
                        exit=E[j],
                        maturity=E[i + 4],
                        sold=t,
                        buys="|".join(new),
                        amount=b[t],
                        keep=mult(j, i + 4)[t] * (1 - fee) - 1,
                        qqq=mult(j, i + 4)["QQQ"] * F * (1 - fee) - 1,
                        replace=np.mean([mult(j, i + 4)[u] for u in new])
                        * F
                        * (1 - fee)
                        - 1,
                    )
                )
                del b[t]
            b.update({u: cash * F / len(new) for u in new})
    return sum(b.values()) * (1 - fee) - 1


def tests(a):
    x = a.query("months==12").set_index("i")
    y = x[["I", "C", "P", "M", "QQQ", "I_swap", "I_reset", "C_swap", "C_reset"]]
    Z = pd.DataFrame(
        {
            u + "-" + v: 0.2 * (y[u] - y[v])
            for u, v in [
                ("I", "QQQ"),
                ("C", "QQQ"),
                ("P", "QQQ"),
                ("C", "I"),
                ("C", "P"),
                ("C", "M"),
                ("I_swap", "I"),
                ("I_reset", "I_swap"),
                ("C_swap", "C"),
                ("C_reset", "C_swap"),
            ]
        }
    )
    T = x[["growth", "credit", "breadth", "relative"]]
    n = len(x)
    rng = np.random.default_rng(20261220)
    ix = ((rng.integers(n, size=(5000, (n + 3) // 4, 1)) + np.arange(4)) % n).reshape(
        5000, -1
    )[:, :n]

    def est(z):
        X = np.column_stack((np.ones(len(z)), T.values[z]))
        V = Z.values[z]
        beta = (
            np.linalg.lstsq(X, V[:, [3, 4]], rcond=None)[0][1:3].T.flatten()
            if np.linalg.matrix_rank(X) == 5
            else [np.nan] * 4
        )
        return np.r_[V.mean(0), beta]

    point = est(np.arange(n))
    boot = np.array([est(j) for j in ix])
    lo, hi = np.nanpercentile(boot, [2.5, 97.5], axis=0)
    p = ((abs(boot - point) >= abs(point)).sum(0) + 1) / (np.isfinite(boot).sum(0) + 1)
    order = np.argsort(p)
    holm = np.zeros_like(p)
    holm[order] = np.minimum(
        1, np.maximum.accumulate(p[order] * np.arange(len(p), 0, -1))
    )
    out = pd.DataFrame(
        dict(
            test=list(Z) + ["CI_growth", "CI_credit", "CP_growth", "CP_credit"],
            mean=point,
            lo=lo,
            hi=hi,
            p=p,
            holm=holm,
            n=n,
            valid=np.isfinite(boot).sum(0),
        )
    )
    print(out.round(5).to_string(index=False))
    write(out, "tests.csv")
    by = []
    for key in ["growth", "credit"]:
        for k, w in x.groupby(key):
            for r in ["C-I", "C-P"]:
                by.append(
                    dict(
                        flag=key,
                        value=k,
                        n=len(w),
                        test=r,
                        effect=Z.loc[w.index, r].mean(),
                    )
                )
    write(by, "states.csv")
    rows = []
    for j in range(16, n):
        train = np.arange(j - 4)  # labels closed strictly before decision
        for col in ["C-I", "C-P"]:
            row = dict(test=col, date=x.decision.iloc[j], observed=Z[col].iloc[j])
            for lab, cols in [("price", ["breadth", "relative"]), ("full", list(T))]:
                A = np.column_stack([np.ones(n), T[cols].values])
                row[lab] = (
                    A[j]
                    @ np.linalg.lstsq(A[train], Z[col].values[train], rcond=None)[0]
                )
            rows.append(row)
    write(rows, "walkforward.csv")
    Z.insert(0, "decision", x.decision)
    write(Z, "effects.csv")


def main():
    rows = []
    sensitive = []
    decomp = []
    events = []
    returns = []
    cand = pd.read_csv(D / "candidates.csv", dtype=str)
    for i, g in enumerate(G):
        d = datestr(q[i])
        ranked = set(names(i, "I"))
        for t in sorted(ranked):
            if i and t in names(i - 1, "I"):
                continue
            prev = any(t in names(j, "I") for j in range(i))
            category = (
                "left"
                if not i
                else (
                    "reentry" if prev else ("first" if t in G[i - 1].index else "gap")
                )
            )
            z = dict(
                i=i,
                date=d,
                symbol=t,
                event=category,
                exit=next(
                    (
                        datestr(q[j])
                        for j in range(i + 1, len(G))
                        if t not in names(j, "I")
                    ),
                    None,
                ),
            )
            for h in [4, 12, 20]:
                for k, l in [(i - h, i), (i, i + h)]:
                    if k >= 0 and l < len(E):
                        z[("pre" if l == i else "post") + str(h * 3)] = (
                            mult(k, l)[t] - mult(k, l)["QQQ"]
                        ) * F
            events.append(z)
        for row in cand[cand.decision_date == d].to_dict("records"):
            t = next(
                (t for t in g.index if g.at[t, "security_id"] == row["security_id"]),
                None,
            )
            if not t:
                t = next(
                    t
                    for t in G[i - 2].index
                    if G[i - 2].at[t, "security_id"] == row["security_id"]
                )
            o = {k: row[k] for k in K}
            o["entry"] = E[i]
            for h in [2, 4, 12, 20]:
                j = i + h
                if j >= len(E):
                    continue
                for tt, col in [
                    (t, "net"),
                    ("QQQ", "QQQ"),
                    ("SPY", "SPY"),
                    ("SPMO", "SPMO"),
                ]:
                    o[col + str(h * 3)] = mult(i, j)[tt] * F - 1
                if h == 4:
                    o["exit12"] = E[j]
                    o["hold_to_qqq"] = (
                        mult(i, i + 2)[t] * F * mult(i + 2, j)["QQQ"] * F - 1
                    )
            returns.append(o)
        if i < 4:
            continue
        prev = G[i - 4]
        com = prev.index.intersection(g.index)
        com = com[prev.loc[com, "issuer_id"] == g.loc[com, "issuer_id"]]
        v = prev.loc[com, "cap"] * px.loc[q[i], com] / px.loc[q[i - 4], com]
        for t in names(i, "C"):
            h = prev.at[t, "cap_rank"]
            a = prev.loc[com].at[t, "cap_rank"]
            b = (prev.loc[com, "cap"] > prev.at[t, "cap"]).sum() + 1
            c = (v > v[t]).sum() + 1
            e = (g.loc[com, "cap"] > g.at[t, "cap"]).sum() + 1
            f = g.at[t, "cap_rank"]
            decomp.append(
                dict(
                    i=i,
                    date=d,
                    symbol=t,
                    prior=h,
                    now=f,
                    departures=h - b,
                    price=b - c,
                    implied_shares_and_residual=c - e,
                    arrivals=e - f,
                    enters12=any(t in names(l, "I") for l in range(i + 1, i + 5))
                    if i + 4 < len(G)
                    else None,
                )
            )
        m = g.state_month.iloc[0]
        assert flags.at[m, "growth_up"] == float(st.at[m, "L_output"] > 0)
        d0 = ends[pd.Period(m)]
        mom0 = mom(d0)
        for h in [2, 4, 12, 20]:
            j = i + h
            if j >= len(E):
                continue
            o = dict(
                i=i,
                decision=d,
                entry=E[i],
                exit=E[j],
                months=h * 3,
                state=m,
                growth=flags.at[m, "growth_up"],
                credit=flags.at[m, "credit_stress"],
                breadth=(mom0.reindex(G[i - 1].index).dropna() > 0).mean(),
                relative=mom0.QQQ - mom0.SPY,
            )
            for t in ["QQQ", "SPY", "SPMO"]:
                o[t] = mult(i, j)[t] * F - 1
            for r in "ICPM":
                o[r] = equal(i, j, r)
            if h == 4:
                for r in "IC":
                    o[r + "_swap"] = path(i, r, False)
                    o[r + "_reset"] = path(i, r, True)
                for r in "ICP":
                    for k, omit, cap in [
                        (3, (), False),
                        (10, (), False),
                        (5, (), True),
                    ] + [
                        (5, z, False)
                        for z in [
                            ("NVDA",),
                            ("MSFT",),
                            ("AAPL",),
                            ("NVDA", "MSFT", "AAPL"),
                        ]
                    ]:
                        sensitive.append(
                            dict(
                                date=d,
                                rule=r,
                                k=k,
                                omit="|".join(omit),
                                weighted=cap,
                                effect=0.2 * (equal(i, j, r, k, omit, cap) - o["QQQ"]),
                            )
                        )
            rows.append(o)
    a = pd.DataFrame(rows)
    assert not a[["I", "C", "P", "M", "QQQ"]].isna().any().any()
    write(a, "cohorts.csv")
    write(returns, "returns.csv")
    write(events, "events.csv")
    write(decomp, "rank_changes.csv")
    write(exits, "exits.csv")
    write(sensitive, "sensitivity.csv")
    tests(a)
    print(
        a.groupby("months")[
            [
                "QQQ",
                "SPY",
                "SPMO",
                "I",
                "C",
                "P",
                "M",
                "I_swap",
                "C_swap",
                "I_reset",
                "C_reset",
            ]
        ]
        .mean()
        .round(5)
        .to_string()
    )


if __name__ == "__main__":
    main()
