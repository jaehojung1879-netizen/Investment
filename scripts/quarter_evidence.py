"""Rebuild the embedded historical panel from the private archive. No raw prices exported.
Run python scripts/quarter_evidence.py /path/to/archive from the repo root.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DRAWS = 20000
SEED = 20270102
RATIOS = (0, 20, 30, 50)


def mix(cap, financial, pct):
    allocation = np.array([1 - pct / 100, pct / 100])
    result = []
    for i, pair in enumerate(zip(cap, financial, strict=True)):
        if i % 3 == 0:
            w = allocation.copy()
        w *= 1 + np.array(pair)
        result.append(w.sum() - 1)
        w /= w.sum()
    return np.array(result)


def holm(p):
    order = np.argsort(p)
    adjusted = np.zeros_like(p, dtype=float)
    adjusted[order] = np.minimum(1, np.maximum.accumulate(p[order] * np.arange(len(p), 0, -1)))
    return adjusted


def inference(logs, pairs, block):
    # Same time indices across all strategies. Test the mean paired log difference (equal CAGR).
    n = len(logs)
    d = logs[:, pairs[:, 0]] - logs[:, pairs[:, 1]]
    observed = d.mean(axis=0)
    rng = np.random.default_rng(SEED)
    starts = rng.integers(n, size=(DRAWS, (n + block - 1) // block, 1))
    sample = (starts + np.arange(block)).reshape(DRAWS, -1)[:, :n] % n
    counts = np.array([np.bincount(x, minlength=n) for x in sample])
    errors = counts @ d / n - observed
    se = errors.std(axis=0, ddof=1)
    if not np.all(se > 0):
        raise ValueError("degenerate test")
    t = np.abs(observed / se)
    null = np.abs(errors / se)
    raw = ((null >= t).sum(axis=0) + 1) / (DRAWS + 1)
    maximum = null.max(axis=1)
    joint = ((maximum[:, None] >= t).sum(axis=0) + 1) / (DRAWS + 1)
    critical = np.quantile(maximum, .95)
    return np.column_stack((raw, holm(raw), joint, 100 * np.expm1(12 * (observed - critical * se)),
                            100 * np.expm1(12 * (observed + critical * se))))


def panel(folder):
    sys.path.insert(0, str(folder / "EXPECTATIONS-01-handoff/code"))
    from osap_returns import restore

    inputs = ["candidates.csv", "blend/members.csv", "blend/monthly.csv", "blend/phases.csv",
              "FINAL-EDGE-01/ledger/월별_선정_탈락_원장.csv.gz",
              "EXPECTATIONS-01-handoff/tables/id-crosswalk.csv",
              "EXPECTATIONS-01-handoff/data/osap_return_inputs_1999_2025.parquet",
              "EXPECTATIONS-01-handoff/code/osap_returns.py"]
    paths = [folder / x for x in inputs]
    a, members = pd.read_csv(paths[0]), pd.read_csv(paths[1])
    base = pd.read_csv(paths[2], index_col=0).loc[201404:202511, ["SPY", "QQQ"]]
    base["E"] = pd.read_csv(paths[3], index_col=0).loc[base.index, "교정E 연결+8개|시작위상0"]
    e = pd.read_csv(paths[4])
    e = e[e.교정Top5].sort_values("교정순위")
    cross = pd.read_csv(paths[5]).set_index("ticker").permno
    names = cross.to_dict()
    display = {v: k for k, v in names.items()}
    a = a[a.decision_date.between("2014-03-01", "2025-09-30") & (a.cap_rank <= 20)].copy()
    a["id"] = a.ticker.replace({"FB": "META", "BRK-B": "BRK.B"}).map(names).astype(int)
    data = pd.read_parquet(paths[6])
    financial = e[(e.선정월 % 100 % 3 == 0) & e.선정월.between(201312, 202509)]
    ids = set(a.id) | set(financial.permno)
    ret = restore(data[data.permno.isin(ids)]).pivot(index="yyyymm", columns="permno", values="ret")
    # Carry prior holdings to reproduce the first financial turnover exactly.
    previous = pd.Series(dtype=float)
    rebuilt = {}
    for t, group in financial.groupby("선정월"):
        w = pd.Series(.2, index=group.permno.tolist())
        cost = w.sub(previous, fill_value=0).abs().sum() * .0025
        for m in ret.index[ret.index > t][:3]:
            y = ret.loc[m, w.index]
            if y.isna().any():
                raise ValueError("missing financial return")
            w *= 1 + y
            rebuilt[m] = w.sum() - 1 - cost
            w /= w.sum()
            cost = 0
        previous = w
    np.testing.assert_allclose(pd.Series(rebuilt).loc[base.index], base.E, atol=1e-7, rtol=0)
    caps = {k: [] for k in range(1, 21)}
    prior = {k: pd.Series(dtype=float) for k in caps}
    quarters = []
    for i, (date, g) in enumerate(a.groupby("decision_date")):
        g = g.sort_values("cap_rank")
        t = int(date[:7].replace("-", ""))
        months = base.index[3*i:3*i+3]
        if list(g.cap_rank) != list(caps) or g.id.nunique() != 20 or t != 201403 + i // 4 * 100 + i % 4 * 3:
            raise ValueError(date)
        picks = g.ticker.iloc[:5].tolist()
        if set(picks) != set(members[members.cap & (members.t == t)].ticker):
            raise ValueError("cap mismatch")
        leg = e[e.선정월 == t]
        if len(leg) != 5 or leg.permno.nunique() != 5 or set(leg.교정순위) != set(range(1, 6)):
            raise ValueError("financial mismatch")
        fin = [[display.get(x.permno, x.종목), int(x.유효신호수), int(x.permno)] for x in leg.itertuples()]
        quarters.append(dict(date=date, end=int(months[-1]), cap=picks, fin=fin))
        sub = ret.loc[months, g.id.tolist()]
        if sub.isna().any().any():
            raise ValueError("incomplete return")
        for k in caps:
            weights = pd.Series(1/k, index=g.id.iloc[:k].tolist())
            fee = weights.sub(prior[k], fill_value=0).abs().sum() * .0025
            for _, row in sub.iterrows():
                after = weights * (1 + row.loc[weights.index])
                caps[k].append(after.sum() - 1 - fee)
                weights, fee = after / after.sum(), 0
            prior[k] = weights
    if len(quarters) != 47 or len(base) != 140:
        raise ValueError("period")
    all_returns = {key: base[key].values for key in base}
    for k in caps:
        for pct in RATIOS:
            all_returns[f"{k}/{pct}"] = mix(caps[k], base.E.values, pct)
    frame = pd.DataFrame(all_returns, index=base.index)
    if not np.isfinite(frame.values).all() or frame.min().min() <= -1:
        raise ValueError("invalid panel")
    keys = ["5/30", "5/0", "E", "SPY", "QQQ"]
    for i, q in enumerate(quarters):
        q["returns"] = (((1 + frame[keys].iloc[i*3:i*3+3]).prod() - 1) * 100).round(5).tolist()
    pairs = [(key, b) for key in frame.columns[2:] for b in ("SPY", "QQQ")] + [("5/30", "5/0")]
    ix = np.array([[frame.columns.get_loc(a), frame.columns.get_loc(b)] for a, b in pairs])
    logs = np.log1p(frame.values)
    stats = {k: inference(logs, ix, k) for k in (6, 12, 24)}
    nav = np.vstack([np.ones(frame.shape[1]), np.exp(logs.cumsum(axis=0))])
    mdd = (nav / np.maximum.accumulate(nav, axis=0) - 1).min(axis=0)
    perf = dict(zip(frame.columns, (np.column_stack((np.expm1(logs.mean(axis=0)*12), mdd))*100).round(5).tolist()))
    tests = [[a, b, *stats[12][i], stats[6][i, 2], stats[24][i, 2]] for i, (a, b) in enumerate(pairs)]
    tests = [[a, b, *np.round(rest, 6).tolist()] for a, b, *rest in tests]
    drawdowns = {}
    dates = [201403] + base.index.tolist()
    for key in keys:
        v = nav[:, frame.columns.get_loc(key)]
        loss = v / np.maximum.accumulate(v) - 1
        trough = int(loss.argmin())
        peak = int(v[:trough+1].argmax())
        recovery = next((dates[j] for j in range(trough+1, len(v)) if v[j] >= v[peak]), None)
        drawdowns[key] = [dates[peak], dates[trough], recovery, int((loss <= -.2).sum())]
    return dict(quarters=quarters, perf=perf, tests=tests, drawdowns=drawdowns, hashes={
        x: hashlib.sha256(p.read_bytes()).hexdigest() for x, p in zip(inputs, paths, strict=True)})


if __name__ == "__main__":
    result = panel(Path(sys.argv[1]))
    js = Path("app.js")
    src = js.read_text(encoding="utf-8")
    before, rest = src.split("/* HISTORICAL_PANEL */")
    _, after = rest.split("/* END_PANEL */")
    value = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    js.write_text(before + "/* HISTORICAL_PANEL */\nconst HISTORY_PANEL = " + value + ";\n/* END_PANEL */" + after,
                  encoding="utf-8")
