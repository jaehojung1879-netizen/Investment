"""Stage 3: the fixed rules of protocol.json applied once to the stored panel. No parameter is searched here.

`python3 study.py` rebuilds every result file from the cached panel, signals and benchmark files.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd

from panel import QE, QQQ, SPY, Panel

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("SFW_CACHE", HERE / "cache"))
COST, HOLD, LAGS = 0.0025, 4, 4
SPLIT_YEAR = pd.Timestamp("2012-12-31")


# ---------------------------------------------------------------- statistics
def newey_west(x, lags: int = LAGS) -> dict:
    x = np.asarray([v for v in x if v is not None and not np.isnan(v)], float)
    n = len(x)
    if n < 8:
        return {"n": n, "annual": None, "se": None, "t": None, "low": None, "high": None, "trackingErrorAnnual": None}
    e = x - x.mean()
    v = e @ e / n
    for k in range(1, min(lags, n - 1) + 1):
        v += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    se = math.sqrt(max(v, 0) / n)
    mean = x.mean()
    return {"n": n, "annual": 4 * mean, "se": 4 * se, "t": mean / se if se else None, "low": 4 * (mean - 1.959964 * se),
            "high": 4 * (mean + 1.959964 * se), "trackingErrorAnnual": float(x.std(ddof=1) * 2)}


def cagr(r: pd.Series) -> float | None:
    r = r.dropna()
    return None if r.empty else float((1 + r).prod() ** (4 / len(r)) - 1)


def drawdown(r: pd.Series) -> float:
    w = np.concatenate([[1.0], (1 + r.dropna()).cumprod()])
    return float((w / np.maximum.accumulate(w) - 1).min())


# ---------------------------------------------------------------- cohorts
def buy_and_hold(panel: Panel, names: list[str], start: pd.Timestamp, periods: int = HOLD, unknown: float = -0.30,
                 weights: list[float] | None = None, cost: float = COST) -> tuple[pd.Series, dict]:
    """Quarterly net returns of one cohort bought at `start` and sold after `periods` quarters, and each name's contribution.

    A name that ends pays its termination value, which is then spread over the remaining names in proportion to value.
    """
    available = [q for q in panel.quarters if q > start][:periods]
    if not names or not available:
        return pd.Series(dtype=float), {}
    w = np.asarray(weights if weights is not None else [1.0] * len(names), float)
    w = w / w.sum() * (1 - cost)
    paths = {c: panel.path(c, start, periods, unknown) for c in names}
    value = dict(zip(names, w))
    worth = {c: 1.0 for c in names}
    dead: set = set()
    total, out, gain = 1.0, {}, dict.fromkeys(names, 0.0)
    for i, q in enumerate(available):
        cash = 0.0
        for c in names:
            if c in dead:
                continue
            step = paths[c][i]
            grown = value[c] * (step[2] / worth[c] if worth[c] > 0 else 0.0)
            gain[c] += (grown - value[c]) / total
            value[c], worth[c] = grown, step[2]
            if step[1].startswith("END"):
                cash += grown
                value[c] = 0.0
                dead.add(c)
        alive = sum(value[c] for c in names if c not in dead)
        if cash and alive > 0:
            for c in names:
                if c not in dead:
                    value[c] *= 1 + cash / alive
            cash = 0.0
        new = sum(value.values()) + cash
        if i == periods - 1:
            new *= 1 - cost
        out[q] = new / total - 1
        total = new
        if cash and alive <= 0:  # every name ended: the proceeds stay in cash to the end of the cohort
            for later in available[i + 1:]:
                out[later] = 0.0
            break
    return pd.Series(out), gain


def overlay(cohorts: dict[pd.Timestamp, pd.Series], quarters: list[pd.Timestamp]) -> pd.Series:
    """Equal mix of the cohorts that are live in each quarter."""
    out = {}
    for q in quarters:
        live = [r[q] for r in cohorts.values() if q in r.index]
        if live:
            out[q] = float(np.mean(live))
    return pd.Series(out, dtype=float)


def label(members: pd.DataFrame, column: str = "xfin") -> pd.Series:
    known = members[column].dropna()
    if known.empty:
        return pd.Series("UNCLASSIFIED", index=members.index)
    cut = float(known.median())
    return members[column].map(lambda v: "UNCLASSIFIED" if v is None or pd.isna(v) else "SELF" if v <= cut else "EXTERNAL")


def groups(members: pd.DataFrame) -> dict[str, list[str]]:
    acc = members["accel"].dropna()
    fast = members["accel"] >= acc.median() if len(acc) else pd.Series(False, index=members.index)
    fast = fast & members["accel"].notna()
    self_ = members["group"] == "SELF"
    return {"A": list(members["cusip"]), "B": list(members.loc[self_, "cusip"]), "C": list(members.loc[fast, "cusip"]),
            "D": list(members.loc[self_ & fast, "cusip"]), "EXTERNAL": list(members.loc[members["group"] == "EXTERNAL", "cusip"]),
            "UNCLASSIFIED": list(members.loc[members["group"] == "UNCLASSIFIED", "cusip"])}


def run(panel: Panel, members: pd.DataFrame, names: tuple[str, ...] = ("A", "B", "C", "D", "EXTERNAL", "UNCLASSIFIED"), periods: int = HOLD,
        unknown: float = -0.30, delay: int = 0, value_weight: bool = False, drop: frozenset = frozenset(), cost: float = COST):
    """Overlapping-cohort return series per group, plus each security's summed contribution."""
    cohorts: dict = {g: {} for g in names}
    contribution: dict = {g: {} for g in names}
    for t, m in members.groupby("formation"):
        picks = groups(m)
        size = dict(zip(m["cusip"], m["value"]))
        for g in names:
            start, chosen = t, [c for c in picks[g] if c not in drop]
            if delay:
                start = t + delay * QE
                moved = [carry(panel, c, t, delay) for c in chosen]
                size |= {b: size[a] for a, b in zip(chosen, moved) if b}
                chosen = list(dict.fromkeys(c for c in moved if c))
            if start not in panel.price:
                continue
            w = [size[c] for c in chosen] if value_weight else None
            r, gain = buy_and_hold(panel, chosen, start, periods, unknown, w, cost)
            if len(r):
                cohorts[g][t] = r
                for c, v in gain.items():
                    contribution[g][c] = contribution[g].get(c, 0.0) + v / periods
    return {g: overlay(cohorts[g], panel.quarters) for g in names}, contribution


def carry(panel: Panel, cusip: str, t: pd.Timestamp, delay: int) -> str | None:
    """The security to buy `delay` quarters later, or None when it can no longer be bought."""
    q = t
    for _ in range(delay):
        q = q + QE
        if (cusip, q) in panel.link:
            cusip = panel.link[cusip, q][0]
    return cusip if q in panel.price and cusip in panel.price[q] else None


# ---------------------------------------------------------------- benchmark
def distributions(path: Path) -> pd.Series:
    d = pd.read_csv(path)
    d["exDate"] = pd.to_datetime(d["exDate"])
    return d.set_index("exDate")["amount"].astype(float)


def yahoo_dividends(path: Path) -> pd.Series:
    events = json.loads(path.read_text())["chart"]["result"][0]["events"]["dividends"].values()
    return pd.Series({pd.Timestamp(e["date"], unit="s").normalize(): float(e["amount"]) for e in events}).sort_index()


def fund_returns(panel: Panel, cusips: tuple[str, ...], paid: pd.Series, first: pd.Timestamp | None = None) -> pd.Series:
    """13F price change of a fund plus the distributions that went ex in the quarter, over the opening price."""
    out = {}
    for a, b in zip(panel.quarters, panel.quarters[1:]):
        p0 = next((panel.price[a][c] for c in cusips if c in panel.price[a]), None)
        p1 = next((panel.price[b][c] for c in cusips if c in panel.price[b]), None)
        if p0 is None or p1 is None or (first is not None and a < first):
            continue
        k = next((panel.split[c, b] for c in cusips if (c, b) in panel.split), 1.0)
        out[b] = p1 * k / p0 - 1 + float(paid[(paid.index > a) & (paid.index <= b)].sum()) / p0
    return pd.Series(out)


# ---------------------------------------------------------------- leaders
def leader3(panel: Panel, cost: float = COST) -> tuple[pd.Series, dict]:
    out, picks, held, total = {}, {}, {}, 1.0
    for t in panel.quarters[4:-1]:
        top = panel.winners(t, financials=True, count=30, share=1.0).sort_values(["momentum", "cusip"], ascending=[False, True]).head(3)
        chosen = list(top["cusip"])
        target = {c: total / 3 for c in chosen}
        traded = sum(abs(target.get(c, 0.0) - held.get(c, 0.0)) for c in {*target, *held})
        invested = total - cost * traded
        value = {}
        for c in chosen:
            name, status, worth = panel.path(c, t, 1)[0]
            value[name] = value.get(name, 0.0) + invested / 3 * worth
        new = sum(value.values())
        out[t + QE] = new / total - 1
        picks[t] = chosen
        held, total = value, new
    return pd.Series(out), picks


def recovery(r: pd.Series) -> dict:
    """Quarters from the worst peak until the peak value is regained (None: not regained in the sample)."""
    w = pd.concat([pd.Series([1.0]), (1 + r).cumprod()])
    peak = w.cummax()
    low = int((w / peak - 1).to_numpy().argmin())
    top = int(w.to_numpy()[: low + 1].argmax())
    after = [i for i in range(low, len(w)) if w.iloc[i] >= w.iloc[top]]
    under = 0
    run_ = 0
    for x in (w < 1).to_numpy():
        run_ = run_ + 1 if x else 0
        under = max(under, run_)
    return {"peakToRecoveryQuarters": after[0] - top if after else None, "longestBelowInitialCapitalQuarters": under}


# ---------------------------------------------------------------- decomposition (selection_value.decompose_edge principle)
def decompose(book: pd.Series, benchmark: pd.Series) -> dict:
    """Annual geometric gap = arithmetic gap + difference in compounding (volatility) drag."""
    j = pd.concat([book, benchmark], axis=1).dropna()
    b, m = j.iloc[:, 0], j.iloc[:, 1]
    geometric = 4 * (np.log1p(b).mean() - np.log1p(m).mean())
    arithmetic = 4 * (b.mean() - m.mean())
    return {"geometricLog": float(geometric), "arithmetic": float(arithmetic), "compounding": float(geometric - arithmetic),
            "volatilityRatio": float(b.std(ddof=1) / m.std(ddof=1))}


def detectable(tracking_error: float, years: float) -> float:
    """Annual edge found with 80% probability by a two-sided 5% test."""
    return (1.959964 + 0.841621) * tracking_error / math.sqrt(years)


def decide(x: dict) -> tuple[str, dict]:
    c = {"1": x["selfMinusExternal"]["annual"] >= 0.03 and x["selfMinusExternal"]["t"] >= 2.0,
         "2": x["selfMinusSpy"]["annual"] >= 0.02 and x["selfMinusSpy"]["t"] >= 1.65,
         "3": x["selfMinusAll"]["annual"] > 0,
         "4": all(x["periods"][p][k] > 0 for p in ("first", "second") for k in ("selfMinusExternal", "selfMinusSpy")),
         "5": x["withoutTop10MinusSpy"] > 0,
         "6": x["delayedMinusSpy"] > 0,
         "7": all(v > 0 for v in x["unknownSensitivity"].values()),
         "8": x["broadSplit"] > 0}
    c = {k: bool(v) for k, v in c.items()}
    if all(c.values()):
        return "ADOPT_CANDIDATE", c
    if x["selfMinusExternal"]["high"] < 0.03:
        return "REJECT", c
    return "INCONCLUSIVE", c


# ---------------------------------------------------------------- the run
def gap(a: pd.Series, b: pd.Series) -> dict:
    j = pd.concat([a, b], axis=1, join="inner").dropna()
    d = j.iloc[:, 0] - j.iloc[:, 1]
    out = newey_west(d)
    out["geometricGap"] = cagr(j.iloc[:, 0]) - cagr(j.iloc[:, 1])
    if out["trackingErrorAnnual"]:
        out["detectable80pct"] = detectable(out["trackingErrorAnnual"], out["n"] / 4)
    return out


def describe(r: pd.Series) -> dict:
    return {"quarters": int(r.notna().sum()), "cagr": cagr(r), "arithmeticAnnual": float(4 * r.mean()), "volatilityAnnual": float(2 * r.std(ddof=1)),
            "maxDrawdownQuarterly": drawdown(r)}


def split_periods(r: pd.Series) -> dict[str, pd.Series]:
    return {"first": r[r.index <= SPLIT_YEAR], "second": r[r.index > SPLIT_YEAR]}


def sell_rule(panel: Panel, members: pd.DataFrame) -> pd.Series:
    """Hold a self-funded winner until it stops being one: the current SELF list, equal weight, cost on traded weight."""
    held: dict = {}
    total, out = 1.0, {}
    for t, m in members.groupby("formation"):
        chosen = list(m.loc[m["group"] == "SELF", "cusip"])
        keep = {c: v for c, v in held.items() if c in chosen}
        fresh = [c for c in chosen if c not in keep]
        cash = total - sum(keep.values())
        target = dict(keep)
        for c in fresh:
            target[c] = cash / len(fresh)
        if not fresh and keep:
            target = {c: v + cash * v / sum(keep.values()) for c, v in keep.items()}
        traded = sum(abs(target.get(c, 0) - held.get(c, 0)) for c in {*target, *held})
        scale = 1 - COST * traded / total
        value = {}
        for c, v in target.items():
            name, _, worth = panel.path(c, t, 1)[0]
            value[name] = value.get(name, 0.0) + v * scale * worth
        new = sum(value.values())
        out[t + QE] = new / total - 1
        held, total = value, new
    return pd.Series(out)


def technology(sic: str) -> bool:
    code = int(sic) if str(sic).isdigit() else 0
    return 3570 <= code <= 3579 or 3660 <= code <= 3679 or 7370 <= code <= 7379


def attribution(panel: Panel, members: pd.DataFrame) -> dict:
    """Mean cross-sectional slope of the four-quarter return on SELF, with and without the usual explanations."""
    rows = []
    for t, m in members[members["group"].isin(["SELF", "EXTERNAL"])].groupby("formation"):
        for r in m.itertuples():
            path = panel.path(r.cusip, t, HOLD)
            if len([q for q in panel.quarters if q > t]) >= HOLD:
                rows.append((t, r.group == "SELF", math.log(r.value), r.momentum, r.profit, str(r.sic)[:2], path[-1][2] - 1))
    d = pd.DataFrame(rows, columns=["t", "self", "size", "momentum", "profit", "sector", "ret"])
    out = {}
    for name, controls in {"none": [], "size": ["size"], "momentum": ["momentum"], "profit": ["profit"], "sector": ["sector"],
                           "all": ["size", "momentum", "profit", "sector"]}.items():
        slopes = []
        for _, g in d.groupby("t"):
            g = g.dropna(subset=[c for c in controls if c != "sector"])
            x = [np.ones(len(g)), g["self"].astype(float)]
            x += [g[c].rank(pct=True) for c in controls if c != "sector"]
            x = np.column_stack(x)
            if "sector" in controls:
                dummies = pd.get_dummies(g["sector"], drop_first=True).to_numpy(float)
                x = np.column_stack([x, dummies])
            if len(g) > x.shape[1] + 5:
                slopes.append(np.linalg.lstsq(x, g["ret"].to_numpy(float), rcond=None)[0][1])
        s = newey_west(slopes)
        out[name] = {"annual": s["annual"] / 4 if s["annual"] is not None else None, "t": s["t"], "n": s["n"]}
    return out


def overheating(panel: Panel, members: pd.DataFrame) -> list[dict]:
    out = []
    for t, m in members[members["sic"].map(technology)].groupby("formation"):
        names = list(m["cusip"])
        if len(names) < 5 or t + HOLD * QE not in panel.price:
            continue
        r, _ = buy_and_hold(panel, names, t, HOLD, cost=0.0)
        out.append({"formation": str(t.date()), "names": len(names), "medianFinancing": None if m["xfin"].dropna().empty else float(m["xfin"].median()),
                    "next4qReturn": float((1 + r).prod() - 1), "next4qMaxDrawdown": drawdown(r)})
    return out


def evaluate(panel: Panel, members: pd.DataFrame, spy: pd.Series, qqq: pd.Series, secondary: bool = True) -> tuple[dict, pd.DataFrame]:
    """`secondary=False`: revenue acceleration missed its data bar, so rungs C and D are not computed at all."""
    main, contribution = run(panel, members, ("A", "B", "C", "D", "EXTERNAL", "UNCLASSIFIED") if secondary else ("A", "B", "EXTERNAL", "UNCLASSIFIED"))
    two = ("A", "B", "EXTERNAL")
    first = {"selfMinusExternal": gap(main["B"], main["EXTERNAL"]), "selfMinusSpy": gap(main["B"], spy), "selfMinusAll": gap(main["B"], main["A"])}
    periods = {k: {"selfMinusExternal": gap(split_periods(main["B"])[k], split_periods(main["EXTERNAL"])[k])["annual"],
                   "selfMinusSpy": gap(split_periods(main["B"])[k], split_periods(spy)[k])["annual"]} for k in ("first", "second")}
    ranked = sorted(contribution["B"].items(), key=lambda x: (-x[1], x[0]))[:10]
    without, _ = run(panel, members, ("B",), drop=frozenset(c for c, _ in ranked))
    delayed, _ = run(panel, members, ("B",), delay=1)
    unknown = {}
    for u in (0.0, -1.0):
        r, _ = run(panel, members, ("B", "EXTERNAL"), unknown=u)
        unknown[str(u)] = gap(r["B"], r["EXTERNAL"])["annual"]
    broad = members.assign(group=members.groupby("formation", group_keys=False)[["broad"]].apply(lambda g: label(g, "broad")))
    b, _ = run(panel, broad, ("B", "EXTERNAL"))
    x = first | {"periods": periods, "top10": [{"cusip": c, "contribution": v} for c, v in ranked], "withoutTop10MinusSpy": gap(without["B"], spy)["annual"],
                 "delayedMinusSpy": gap(delayed["B"], spy)["annual"], "unknownSensitivity": unknown,
                 "broadSplit": gap(b["B"], b["EXTERNAL"])["annual"], "broadSplitDetail": gap(b["B"], b["EXTERNAL"])}
    verdict, conditions = decide(x)
    lead, picks = leader3(panel)
    early = {"leader3": split_periods(lead)["first"], "spy": split_periods(spy)["first"], "qqq": split_periods(qqq)["first"]}
    early["spy"] = early["spy"].reindex(early["leader3"].index)
    lead_result = {k: describe(v) for k, v in early.items()} | {"recovery": recovery(early["leader3"]), "firstReturnQuarter": str(early["leader3"].index[0].date())}
    lead_result["later"] = {"leader3": describe(split_periods(lead)["second"]), "spy": describe(split_periods(spy)["second"]), "qqq": describe(split_periods(qqq)["second"])}
    lead_result["verdict"] = ("LEADER3_REJECT" if lead_result["leader3"]["cagr"] < lead_result["spy"]["cagr"] or lead_result["leader3"]["maxDrawdownQuarterly"] < -0.60
                              else "LEADER3_NOT_REJECTED")
    lead_result["picks"] = {str(t.date()): [f"{c} {panel.issuer[t].get(c, '').strip()}" for c in v] for t, v in picks.items()}
    ladder = {k: describe(main[k]) | {"minusSpy": gap(main[k], spy)} for k in main} | {"SPY": describe(spy), "QQQ": describe(qqq)}
    auxiliary = {"ladderSteps": {f"{a}-{b_}": gap(main[a], main[b_]) for a, b_ in (("B", "A"), ("C", "A"), ("D", "A"), ("D", "B"), ("D", "C")) if a in main and b_ in main}}
    sold = sell_rule(panel, members)
    auxiliary["sellRule"] = {"untilStatusChange": describe(sold), "fixedYear": describe(main["B"].reindex(sold.index)), "difference": gap(sold, main["B"])}
    tech = members[members["sic"].map(technology)]
    for name, kw in {"technologyOnly": {"members": tech}, "valueWeighted": {"value_weight": True}, "hold8": {"periods": 8}, "hold12": {"periods": 12}}.items():
        r, _ = run(panel, kw.pop("members", members), two, **kw)
        auxiliary[name] = {"selfMinusExternal": gap(r["B"], r["EXTERNAL"]), "selfMinusSpy": gap(r["B"], spy)}
    auxiliary["attributionFourQuarterReturn"] = attribution(panel, members)
    auxiliary["technologyOverheating"] = overheating(panel, members)
    auxiliary["decomposition"] = {"selfVsSpy": decompose(main["B"], spy), "selfVsExternal": decompose(main["B"], main["EXTERNAL"]), "allVsSpy": decompose(main["A"], spy)}
    table = pd.DataFrame(main | {"SPY": spy, "QQQ": qqq, "LEADER3": lead}).rename(columns={"EXTERNAL": "EXTERNAL_WINNERS"})
    table = table[table["A"].notna() | table["LEADER3"].notna()]
    return {"verdict": verdict, "conditions": conditions, "secondaryHypothesis": "MEASURED" if secondary else "DATA_BLOCKED", "primary": x, "ladder": ladder, "leader3": lead_result, "auxiliary": auxiliary}, table


def later_returns(panel: Panel, members: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in members.itertuples():
        path = panel.path(r.cusip, r.formation, HOLD)
        worth, cells = 1.0, {}
        for i, (_, _, w) in enumerate(path):
            cells[f"r{i + 1}"] = round(w / worth - 1, 6) if worth else None
            worth = w
        ends = [s[4:] for _, s, _ in path if s.startswith("END")]
        rows.append(cells | {"termination": ends[0] if ends else ""})
    return pd.DataFrame(rows, index=members.index)


def main() -> None:
    commit = os.environ["PROTOCOL_COMMIT"]  # the rules must have been committed before this runs
    gates = json.loads((HERE / "results" / "gates.json").read_text())
    if not gates["allPassed"]:
        raise SystemExit("DATA_BLOCKED: a data gate failed, no portfolio outcome is computed")
    panel = Panel()
    members = pd.read_parquet(ROOT / "members.parquet")
    spy = fund_returns(panel, (SPY,), distributions(ROOT / "aux" / "ssga_spy.csv"))
    qqq = fund_returns(panel, QQQ, yahoo_dividends(ROOT / "aux" / "yahoo_QQQ.json"), pd.Timestamp("1999-03-31"))
    first = members["formation"].min()
    result, table = evaluate(panel, members, spy[spy.index > first], qqq[qqq.index > first], gates["secondary"]["allPassed"])
    result["protocolCommit"] = commit
    folder = HERE / "results"
    (folder / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=float) + "\n")
    table.round(8).to_csv(folder / "quarterly_returns.csv", index_label="quarter")
    print(json.dumps({"verdict": result["verdict"], "conditions": result["conditions"]}))


if __name__ == "__main__":
    main()
