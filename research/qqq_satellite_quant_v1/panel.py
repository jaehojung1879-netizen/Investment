from pathlib import Path
import numpy as np, pandas as pd, gzip, json, hashlib

D = Path(__file__).resolve().parent
K = ["decision_date", "issuer_id", "security_id", "universe_version"]


def write(x, f):
    pd.DataFrame(x).to_csv(D / f, index=False, float_format="%.12g")


def read(t):
    return json.load(gzip.open("cache/" + t + ".gz"))


def days(t):
    return (
        pd.to_datetime(t, unit="s", utc=True)
        .tz_convert("America/New_York")
        .tz_localize(None)
        .normalize()
    )


def load():
    if Path("daily.pkl").exists():
        return pd.read_pickle("daily.pkl")
    c = {}
    a = {}
    v = {}
    spl = {}
    for f in sorted(Path("cache").glob("*.gz")):
        t = f.stem
        if t.startswith("sec_"):
            continue
        j = read(t)["chart"]["result"][0]
        dt = days(j["timestamp"])
        c[t] = (
            pd.Series(j["indicators"]["quote"][0]["close"], index=dt)
            .groupby(level=0)
            .last()
        )
        a[t] = (
            pd.Series(j["indicators"]["adjclose"][0]["adjclose"], index=dt)
            .groupby(level=0)
            .last()
        )
        v[t] = pd.Series(
            {
                days(k["date"]): k["amount"]
                for k in j.get("events", {}).get("dividends", {}).values()
            },
            dtype=float,
        )
        spl[t] = pd.Series(
            {
                days(k["date"]): k["numerator"] / k["denominator"]
                for k in j.get("events", {}).get("splits", {}).values()
            },
            dtype=float,
        )
    out = [pd.DataFrame(z).reindex(c["SPY"].dropna().index) for z in (c, a, v, spl)]
    pd.to_pickle(out, "daily.pkl")
    return out


px, tr, dv, spl = load()
cal = px.index
ends = cal.to_series().groupby(cal.to_period("M")).last()
first = cal.to_series().groupby(cal.to_period("M")).first()
q = list(ends[(ends.dt.month % 3 == 0) & (ends >= "2014-03-01")])
E = [first[d.to_period("M") + 1] for d in q]


def mom(d):
    m = d.to_period("M")
    return tr.loc[ends[m - 1]] / tr.loc[ends[m - 12]] - 1


def datestr(d):
    return d.strftime("%Y-%m-%d")


def select(g, r, k=5, omit=()):
    g = g[~g.index.isin(omit)]
    if r != "I":
        g = g[g.cap_rank.between(6, 50)]
        col = {"C": "gain", "P": "mom_12_1"}[r]
        g = g.dropna(subset=[col]).sort_values(
            [col, "cap_rank", "issuer_id"], ascending=[False, True, True]
        )
    return g.head(k)


def panel():
    s = pd.read_csv("352/results/US/candidate-support.csv.gz", parse_dates=["date"])
    ids = {r["ticker"]: int(r["cik_str"]) for r in json.load(open("test3")).values()}
    snaps = json.load(gzip.open("snap.gz"))["snapshots"]
    bydate = {r["date"]: r["rows"] for r in snaps}
    for row in snaps:
        for t, h in row["rows"].items():
            if h["cik"]:
                ids[t] = int(h["cik"])
    G = []
    stats = []
    pairs = []
    links = []
    hs = []
    exc = []
    for i, d in enumerate(q):
        w = s.date[s.date <= d].max()
        if (d - w).days > 8:
            break
        b = s[s.date == w]
        g = b[b.reason == "IN_REPLICA"].copy().set_index("priceTicker")
        g["cap"] = g.proxyWeight * (px.loc[d] / px.loc[w])
        g["mom_12_1"] = mom(d)
        g["issuer_id"] = [
            str(
                int(bydate.get(z.snapshot, {}).get(z.member, {}).get("cik") or ids[t])
            ).zfill(10)
            for t, z in g.iterrows()
        ]
        for t, until, cik in [
            ("XOM", "2026-07-01", 34088),
            ("BLK", "2024-10-01", 1364742),
            ("DIS", "2019-03-20", 1001039),
            ("AVGO", "2018-04-04", 1441634),
            ("LIN", "2023-03-01", 1707925),
        ]:
            if t in g.index and d < pd.Timestamp(until):
                g.loc[t, "issuer_id"] = str(cik).zfill(10)
        g["ticker"] = g.member
        g["sector"] = g.industry
        g["security_id"] = "US-" + g.issuer_id + "-" + g.ticker
        g["decision_date"] = datestr(d)
        g["universe_version"] = "SAT01-352-e950496-Q-v1"
        g["available_at"] = (
            datestr(d)
            + "T"
            + ("13" if datestr(d) in ["2015-12-24"] else "16")
            + ":00:00"
            + d.tz_localize("America/New_York").strftime("%z")
        )
        g["state_month"] = str(d.to_period("M") - 1)
        for t in g.index[~(g.cap > 0)]:
            exc.append([datestr(d), t, "price_gap"])
        g = (
            g[g.cap > 0]
            .sort_values(["cap", "issuer_id"], ascending=[False, True])
            .drop_duplicates("issuer_id")
        )
        g["cap_rank"] = np.arange(len(g)) + 1
        g["prior_rank_12m"] = (
            G[i - 4]
            .cap_rank.reindex(g.index)
            .where(G[i - 4].issuer_id.reindex(g.index) == g.issuer_id)
            if i >= 4
            else np.nan
        )
        g["gain"] = g.prior_rank_12m - g.cap_rank
        g["candidate_role"] = np.select(
            [g.cap_rank <= 5, g.cap_rank <= 50],
            ["incumbent", "challenger"],
            default="control",
        )
        g["baseline_slot"] = g.cap_rank.where(g.cap_rank <= 5)
        g["eligible"] = 1
        g["missing_reason"] = np.where(g.gain.isna(), "NO_12M_RANK|", "") + np.where(
            g.mom_12_1.isna(), "NO_MOM", ""
        )
        g["missing_reason"] = g.missing_reason.str.rstrip("|")
        g["symbol"] = g.index
        G.append(g)
        stats.append(
            dict(
                decision=datestr(d),
                source=datestr(w),
                listed=len(b),
                proxy=sum(b.reason == "IN_REPLICA"),
                ranked=len(g),
                coverage=len(g) / len(b),
                no_prior=g.iloc[5:50].gain.isna().sum(),
                no_mom=g.iloc[5:50].mom_12_1.isna().sum(),
                **b.reason.value_counts().to_dict(),
            )
        )
        c = select(g, "C")
        z = pd.DataFrame({"log": np.log(g.cap), "mom": g.mom_12_1})
        z = (z - z.mean()) / z.std()
        for t, h in c.iterrows():
            pool = g[(g.sector == h.sector) & ~g.index.isin(c.index)]
            dist = (
                ((z.loc[pool.index] - z.loc[t]) ** 2).sum(axis=1, min_count=2).dropna()
            )
            if len(dist):
                u = dist.idxmin()
                pairs.append(
                    dict(
                        i=i,
                        decision_date=datestr(d),
                        symbol=t,
                        peer=u,
                        issuer_id=h.issuer_id,
                        peer_id=g.loc[u, "issuer_id"],
                        security_id=h.security_id,
                        peer_security_id=g.loc[u, "security_id"],
                        universe_version=h.universe_version,
                        sector=h.sector,
                        distance=dist[u],
                        rank=h.cap_rank,
                        peer_rank=g.loc[u, "cap_rank"],
                        mom=h.mom_12_1,
                        peer_mom=g.loc[u, "mom_12_1"],
                    )
                )
    for i, g in enumerate(G):
        for r in "ICP":
            for j, (t, h) in enumerate(select(g, r).iterrows(), 1):
                for task, u in [("entry", i), ("hold", i + 2)]:
                    if u >= len(G):
                        continue
                    if t not in G[u].index:
                        h2 = h.copy()
                        h2["decision_date"] = datestr(q[u])
                        h2["candidate_role"] = "control"
                        h2["eligible"] = 0
                        h2["missing_reason"] = "HOLD_ONLY_OUTSIDE_PROXY"
                        h2["state_month"] = str(q[u].to_period("M") - 1)
                        h2["available_at"] = G[u].available_at.iloc[0]
                        for k in [
                            "cap_rank",
                            "prior_rank_12m",
                            "mom_12_1",
                            "baseline_slot",
                            "cap",
                            "gain",
                        ]:
                            h2[k] = np.nan
                        hs.append(h2)
                    else:
                        h2 = G[u].loc[t]
                    assert h2.issuer_id == h.issuer_id
                    for arm in ["X0", "X1", "X2", "X3"]:
                        links.append(
                            {
                                **h2[K].to_dict(),
                                "baseline_rule": r,
                                "origin_date": datestr(q[i]),
                                "slot_id": str(j),
                                "task": task,
                                "arm": arm,
                                "baseline_action": "KEEP"
                                if task == "entry"
                                else "HOLD",
                            }
                        )
    cols = (
        K
        + "ticker sector available_at cap_rank prior_rank_12m mom_12_1 baseline_slot candidate_role state_month eligible missing_reason".split()
    )
    allg = pd.concat(G + [pd.DataFrame(hs)]).drop_duplicates(K)
    needed = {(r["decision_date"], r["security_id"]) for r in links} | {
        (r["decision_date"], r["peer_security_id"]) for r in pairs
    }
    allg = allg[
        (allg.cap_rank <= 50)
        | pd.Series(
            [(d, s) in needed for d, s in zip(allg.decision_date, allg.security_id)],
            index=allg.index,
        )
    ]
    cand = allg[cols].sort_values(["decision_date", "cap_rank", "issuer_id"])
    assert not cand.duplicated(K).any()
    write(cand, "candidates.csv")
    write(links, "slots.csv")
    schema = dict(
        key=K,
        fields=cols,
        identifier="strings, ten digit CIK, US-CIK-historical listed symbol. Use all four keys.",
        version="SAT01-352-e950496-Q-v1",
        cutoff="NYSE close, available_at is signal time. Prior weekly #352 proxy updated by close ratio, underlying release times not independently certified.",
        eligible="1 ranked, missing_reason refers to C and P screens independently. 0 hold-only. baseline_slot is I only.",
        slot_key=K + ["baseline_rule", "origin_date", "slot_id", "task", "arm"],
        decisions_extra="packet_id evidence_cutoff baseline_action evidence_action reason_code source_ids abstain model_version prompt_hash".split(),
        returns="excluded; non-blind tickers, retrospective proxy, no point-in-time guarantee",
    )
    (D / "schema.json").write_text(json.dumps(schema, indent=2))
    files = [
        "snap.gz",
        "test3",
        "352/results/US/candidate-support.csv.gz",
        "435/results/tables/states_flags_realtime.csv",
    ] + [
        str(f)
        for f in sorted(Path("cache").glob("*.gz"))
        if not f.name.startswith("sec_")
    ]
    (D / "input.sha256").write_text(
        "".join(
            hashlib.sha256(Path(f).read_bytes()).hexdigest() + "  " + f + "\n"
            for f in files
        )
    )
    write(stats, "coverage.csv")
    write(pairs, "matched_pairs.csv")
    write(pd.DataFrame(exc, columns=["date", "symbol", "reason"]), "gaps.csv")
    pd.to_pickle(G, "G.pkl")
    print(len(G), len(cand), len(links), len(hs), len(pairs))
    print(pd.DataFrame(stats).mean(numeric_only=True))


if __name__ == "__main__":
    panel()
