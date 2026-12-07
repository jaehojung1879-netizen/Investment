"""IAR-ETF-v1 Stage B runner: monthly net economic performance of operated ETFs vs passive benchmarks.

Reads only an input directory of monthly NAV-TR series. Computes nothing without --execute approval gate;
--synthetic runs an invented world for tests. No ML, no weight search, no model fitting.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import base64
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np

Z95, Z80 = 1.645, 0.8416


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def nw_lag(t: int) -> int:
    return max(0, int(4 * (t / 100) ** (2 / 9)))


def nw_mean(x: np.ndarray) -> dict:
    t = len(x)
    if t < 3:
        return {"n": t, "mean": float(x.mean()) if t else None, "se": None, "t": None, "pOneSidedPos": None}
    m = x.mean()
    d = x - m
    lag = nw_lag(t)
    v = float(d @ d) / t
    for k in range(1, lag + 1):
        v += 2 * (1 - k / (lag + 1)) * float(d[k:] @ d[:-k]) / t
    se = math.sqrt(max(v, 0.0) / t)
    tt = m / se if se > 0 else (math.inf if m > 0 else -math.inf if m < 0 else 0.0)
    return {"n": t, "mean": float(m), "se": se, "lag": lag, "t": tt,
            "pOneSidedPos": 1 - phi(tt) if math.isfinite(tt) else (0.0 if tt > 0 else 1.0),
            "mde80OneSided": (Z95 + Z80) * se, "pAsymptotic": True}


def block_ci(x: np.ndarray, block: int, reps: int, seed: int) -> list[float] | None:
    t = len(x)
    if t < 2 * block:
        return None
    rng = np.random.default_rng(seed)
    nb = math.ceil(t / block)
    starts = rng.integers(0, t - block + 1, size=(reps, nb))
    idx = (starts[:, :, None] + np.arange(block)).reshape(reps, -1)[:, :t]
    means = x[idx].mean(axis=1)
    return [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


def holm(ps: dict, status: dict | None = None) -> dict:
    """Holm over the REGISTERED family: an unmeasured member counts with p = 1 (status kept separately)."""
    vals = {k: (1.0 if p is None else p) for k, p in ps.items()}
    items = sorted((p, k) for k, p in vals.items())
    out, run_max, m = {}, 0.0, len(items)
    for i, (p, k) in enumerate(items):
        run_max = max(run_max, min(1.0, (m - i) * p))
        out[k] = run_max
    if status is not None:
        status.update({k: "UNMEASURED_P1" for k, p in ps.items() if p is None})
    return out


def _prev(m: str) -> str:
    y, mo = map(int, m.split("-"))
    mo -= 1
    if mo == 0:
        y, mo = y - 1, 12
    return f"{y:04d}-{mo:02d}"


def load_levels(prep: Path, sym: str, manifest: dict, cutoff: str) -> dict:
    """Hash-verified daily levels and cash. NO return is computed here (preflight-safe)."""
    fund = manifest["coverage"]["funds"].get(sym)
    if fund is None:
        raise ValueError("NO_RECEIPT")
    lv, ch = prep / f"{sym}-levels.csv", prep / f"{sym}-cash.csv"
    if not lv.exists() or not ch.exists():
        raise ValueError("NO_INPUT_FILE")
    if sha256(lv) != fund["levels_sha256"] or sha256(ch) != fund["cash_sha256"]:
        raise ValueError("SHA256_MISMATCH")
    rows = [r for r in csv.DictReader(open(lv, encoding="utf-8")) if r["session"] <= cutoff]
    dates = [r["session"] for r in rows]
    if not dates or dates != sorted(set(dates)):
        raise ValueError("DUPLICATE_OR_UNSORTED_SESSION")
    nav = np.array([float(r["nav_ex_cash"]) for r in rows])
    mc = [r.get("market_close", "") for r in rows]
    px = np.array([float(x) for x in mc]) if all(x not in ("", None) for x in mc) else None
    if (nav <= 0).any() or (px is not None and (px <= 0).any()):
        raise ValueError("NON_POSITIVE_LEVEL")
    idx = {d: i for i, d in enumerate(dates)}
    cash = np.zeros(len(dates))
    for r in csv.DictReader(open(ch, encoding="utf-8")):
        if r["ex_date"] > cutoff:
            continue
        if r["ex_date"] not in idx:
            raise ValueError("CASH_EX_DATE_NOT_A_SESSION")
        cash[idx[r["ex_date"]]] += float(r["gross_cash_per_share"])
    return {"dates": dates, "navLevel": nav, "pxLevel": px, "cash": cash, "idx": idx,
            "segments": manifest["products"].get(sym, {}).get("methodSegments", [])}


def attach_tr(x: dict) -> dict:
    """Total-return indices: gross cash reinvested at the ex-date level (ex-date basis, NOT the pay-date path)."""
    def tri(level):
        g = np.ones(len(level))
        g[1:] = (level[1:] + x["cash"][1:]) / level[:-1]
        return np.cumprod(g)
    x["nav"] = tri(x["navLevel"])
    x["px"] = tri(x["pxLevel"]) if x["pxLevel"] is not None else None
    return x


def month_ends(dates):
    last = {}
    for d in dates:
        last[d[:7]] = d
    return last


def pair_schedule(a: dict, b: dict, path: str = "nav"):
    """Month-end dates on the ACTUAL last session both funds share. No return is computed."""
    if path == "px" and (a["pxLevel"] is None or b["pxLevel"] is None):
        return {}, 0
    common = sorted(set(a["dates"]) & set(b["dates"]))
    la, lb, lc = month_ends(a["dates"]), month_ends(b["dates"]), month_ends(common)
    ok, mism = {}, 0
    for mo, d in lc.items():
        if la[mo] == d and lb[mo] == d:
            ok[mo] = d
        else:
            mism += 1
    return ok, mism


def schedule_labels(ok: dict) -> list:
    return [mo for mo in sorted(ok) if _prev(mo) in ok]


def pair_rows(a: dict, b: dict, path: str = "nav", restrict: set | None = None):
    ok, mism = pair_schedule(a, b, path)
    rows = []
    for mo in schedule_labels(ok):
        if restrict is not None and mo not in restrict:
            continue
        d0, d1 = ok[_prev(mo)], ok[mo]
        ra = float(np.log(a[path][a["idx"][d1]] / a[path][a["idx"][d0]]))
        rb = float(np.log(b[path][b["idx"][d1]] / b[path][b["idx"][d0]]))

        def dy(x, d0=d0, d1=d1):
            lo, hi = x["idx"][d0], x["idx"][d1]
            return float(x["cash"][lo + 1:hi + 1].sum() / x["navLevel"][lo])
        rows.append((mo, d0, d1, ra, rb, dy(a), dy(b)))
    return rows, {"sessionMismatchMonths": mism}


def runs_of(rows):
    out, cur = [], []
    for r in rows:
        if cur and _prev(r[0]) != cur[-1][0]:
            out.append(cur)
            cur = []
        cur.append(r)
    return out + ([cur] if cur else [])


def method_bounds(segments, first_session):
    return sorted(s["from"] for s in segments if s["from"] > first_session)


def method_segments_rows(rows, bounds):
    """Rows split at every boundary; rows crossing a boundary belong to neither side."""
    edges = [""] + bounds + ["9999-99-99"]
    segs = []
    for lo, hi in zip(edges, edges[1:]):
        seg = [r for r in rows if r[1] >= lo and r[2] < hi]
        segs.append({"from": lo or None, "to": hi if hi != "9999-99-99" else None, "rows": seg})
    crossing = [r for r in rows if any(r[1] < b <= r[2] for b in bounds)]
    return segs, len(crossing)


def window_cost(bps_etf: float, bps_bm: float) -> float:
    return 2 * (math.log1p(-bps_etf / 1e4) - math.log1p(-bps_bm / 1e4))


def abs_stats(x: np.ndarray) -> dict:
    n = len(x)
    if n < 3:
        return {}
    w = np.exp(np.cumsum(x))
    peak = np.maximum.accumulate(np.concatenate([[1.0], w]))[1:]
    return {"cagr": float(math.exp(12 * x.mean()) - 1), "annualVol": float(x.std(ddof=1) * math.sqrt(12)),
            "absoluteMDD": float((w / peak - 1).min()), "sharpe": "UNAVAILABLE_NO_MATCHED_RISK_FREE_SERIES"}


def rel_stats(rel: np.ndarray, cost_log: float, block: int, reps: int, seed: int) -> dict:
    """Mean/NW/bootstrap use the cost-adjusted mean (constant shift); path statistics use the GROSS path so
    amortising the exit cost cannot create an artificial risk path."""
    n = len(rel)
    adj = rel + cost_log / n if n else rel
    s = nw_mean(adj)
    s["bootCI95"] = block_ci(adj, block, reps, seed)
    s["meanBasis"] = "COST_ADJUSTED_CONSTANT_SHIFT_PRE_INVESTOR_TAX"
    if n >= 2:
        sd = float(rel.std(ddof=1))
        s["informationRatioAnnGross"] = float(rel.mean() / sd * math.sqrt(12)) if sd > 0 else None
        w = np.exp(np.cumsum(rel))
        peak = np.maximum.accumulate(np.concatenate([[1.0], w]))[1:]
        dd = w / peak - 1
        s["relativeMDDGross"] = float(dd.min())
        under, longest = 0, 0
        for v in dd:
            under = under + 1 if v < 0 else 0
            longest = max(longest, under)
        s["longestUnderperformanceMonthsGross"] = longest
        s["cumulativeLogRelAdj"] = float(adj.sum())
        s["annualizedLogRelAdj"] = float(adj.mean() * 12)
    return s


def horizons(rel: np.ndarray, hs, cost_log: float) -> dict:
    """Rolling and non-overlapping windows over a CONTIGUOUS series. Gross and per-window cost-adjusted
    (entry+exit charged once per window, never amortised)."""
    out, n = {}, len(rel)
    cs = np.concatenate([[0.0], np.cumsum(rel)])
    for h in hs:
        if n < h:
            out[str(h)] = {"status": "NOT_ENOUGH_MONTHS", "months": n}
            continue
        roll = cs[h:] - cs[:-h]
        nonov = np.array([cs[i + h] - cs[i] for i in range(0, n - h + 1, h)])
        out[str(h)] = {"rollingN": len(roll), "grossWinRate": float((roll > 0).mean()),
                       "costAdjWinRate": float((roll + cost_log > 0).mean()),
                       "worstAnnualizedGross": float(roll.min() * 12 / h),
                       "nonOverlappingN": len(nonov), "nonOverlappingGrossWinRate": float((nonov > 0).mean()),
                       "nonOverlappingCostAdjWinRate": float((nonov + cost_log > 0).mean())}
    return out


def terminal_tax_paths(e: np.ndarray, b: np.ndarray, rates) -> dict:
    """HYPOTHETICAL flat rate on each path's own window gain (entry = 1). Not a Korean-resident tax calculation."""
    def after(logw, r):
        w = math.exp(logw)
        return w - r * max(w - 1, 0)
    return {str(r): {"etfAfterTaxWealth": after(float(e.sum()), r), "benchmarkAfterTaxWealth": after(float(b.sum()), r),
                     "logRatio": math.log(after(float(e.sum()), r) / after(float(b.sum()), r))} for r in rates}


def break_even_bps(rel: np.ndarray) -> float | None:
    total = float(rel.sum())
    if total <= 0:
        return 0.0
    lo, hi = 0.0, 5000.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if total + window_cost(mid, 0) > 0:
            lo = mid
        else:
            hi = mid
    return lo


def shrink(m, se, cfg):
    out = {}
    if se in (None, 0):
        return out
    for mu0 in cfg["priorMeans"]:
        for tau in cfg["priorSdMonthly"]:
            w = (1 / tau**2) / (1 / tau**2 + 1 / se**2)
            out[f"mu0={mu0}_tau={tau}"] = {"posteriorMean": w * mu0 + (1 - w) * m, "priorWeight": w}
    return out


def sleeve(re_, rb_, spec):
    wt, bps = spec["auxiliarySleeve"]["sleeveWeight"], spec["costScenarios"]["baseOneWayBps"]
    w, out, turn = wt, [], 0.0
    for e, b in zip(re_, rb_):
        pw = (1 - w) * math.exp(b) + w * math.exp(e)
        out.append(math.log(pw))
        wd = w * math.exp(e) / pw
        turn += abs(wd - wt)
        w = wt
    port = np.array(out)
    cost = turn * bps / 1e4
    adj = port - rb_
    adj = adj - cost / len(adj)
    return {"oneWayBps": bps, "turnoverSum": turn, **{k: v for k, v in nw_mean(adj).items() if k in ("n", "mean", "se", "t")}}


def evaluate_rows(rows, spec, min_months: int = 3):
    """Descriptive evaluation of ONE contiguous run of monthly rows; inferenceEligible flags the registered minimum."""
    inf, cs = spec["inference"]["bootstrap"], spec["costScenarios"]
    if len(rows) < min_months:
        return {"status": "TOO_FEW_MONTHS", "months": len(rows)}
    if len(runs_of(rows)) > 1:
        return {"status": "NONCONTIGUOUS_REFUSED", "months": len(rows), "runMonths": [len(r) for r in runs_of(rows)]}
    re_, rb_ = np.array([r[3] for r in rows]), np.array([r[4] for r in rows])
    de_, db_ = np.array([r[5] for r in rows]), np.array([r[6] for r in rows])
    res = {"status": "COMPUTED", "months": len(rows), "first": rows[0][2], "last": rows[-1][2],
           "inferenceEligible": len(rows) >= spec["abstention"]["minOperatedMonthsForVerdict"]["value"],
           "etfAbsolute": abs_stats(re_), "benchmarkAbsolute": abs_stats(rb_), "scenarios": {}}
    for bps in cs["oneWayExecutionBps"]["grid"]:
        for tax in cs["dividendTaxRate"]["grid"]:
            e, b = re_.copy(), rb_.copy()
            if tax:
                e = e + np.log1p(-tax * de_)
                b = b + np.log1p(-tax * db_)
            sc = rel_stats(e - b, window_cost(bps, 0), inf["blockMonths"], inf["replicates"], inf["seed"])
            sc["cagrDiff"] = float(math.exp(12 * (e.mean() + window_cost(bps, 0) / len(e))) - math.exp(12 * b.mean()))
            sc["dividendTaxLabel"] = "EX_DATE_YIELD_HAIRCUT_APPROXIMATION_NOT_PAY_DATE_PATH" if tax else None
            res["scenarios"][f"bps{bps}_divtax{tax}"] = sc
    rel0 = re_ - rb_
    res["terminalGainTaxHypothetical"] = terminal_tax_paths(re_, rb_, cs["terminalGainTaxRate"]["grid"])
    res["horizons"] = horizons(rel0, spec["horizonsMonths"], window_cost(cs["baseOneWayBps"], 0))
    res["worst3y5y"] = {str(h): (float(min(np.convolve(rel0, np.ones(h), "valid")) * 12 / h) if len(rel0) >= h else None) for h in (36, 60)}
    res["breakEvenOneWayBps"] = break_even_bps(rel0)
    base = res["scenarios"]["bps0_divtax0.0"]
    res["gabShrinkage"] = shrink(base["mean"], base["se"], spec["priors"]["gabShrinkage"])
    res["sleeve80_20"] = sleeve(re_, rb_, spec)
    return res


def controls_of(region_cfg, etf):
    return [region_cfg["primaryBenchmark"]] if "primaryBenchmark" not in etf else [etf["primaryBenchmark"]], list(etf.get("secondary", []))


def runtime_info():
    return {"python": platform.python_version(), "numpy": np.__version__}


def preflight(spec, prepared: Path, manifest: dict) -> dict:
    """Reads and hashes every input and checks schema, calendar and the receipt schedule. Computes NO return and no
    level-derived statistic (no daily change, no diagnostic that selects a size or a date)."""
    problems, info = [], {"runtime": runtime_info(), "funds": {}}
    cutoff = manifest.get("cutoff")
    if cutoff is None or cutoff != manifest.get("coverage", {}).get("complete_month_cutoff"):
        return {"ok": False, "problems": ["CUTOFF_FIELDS_MISSING_OR_DISAGREE"], **info}
    cfgs = spec["nominatedSample"]
    need = set()
    for r in ("KR", "US"):
        need.add(cfgs[r]["primaryBenchmark"])
        for e in cfgs[r]["etfs"]:
            need.add(e["id"])
            need.update(e.get("secondary", []))
    series = {}
    for sym in sorted(need):
        try:
            series[sym] = load_levels(prepared, sym, manifest, cutoff)
            info["funds"][sym] = {"sessions": len(series[sym]["dates"]), "first": series[sym]["dates"][0], "last": series[sym]["dates"][-1]}
        except (ValueError, KeyError) as ex:
            problems.append(f"{sym}:{ex}")
    pairs = manifest["coverage"]["pairs"]
    for r in ("KR", "US"):
        for e in cfgs[r]["etfs"]:
            primary, secs = controls_of(cfgs[r], e)
            for ctrl in primary + secs:
                key = e["id"] if ctrl in primary else f"{e['id']}/{ctrl}"
                if e["id"] not in series or ctrl not in series or key not in pairs:
                    continue
                ok, _ = pair_schedule(series[e["id"]], series[ctrl], "nav")
                labels = schedule_labels(ok)
                want = pairs[key]["nav_cash"]
                got = {"first_month_end": ok[min(ok)] if ok else None, "last_month_end": ok[max(ok)] if ok else None, "return_month_slots": len(labels)}
                if any(got[k] != want[k] for k in got):
                    problems.append(f"{key}:SCHEDULE_DIFFERS_FROM_RECEIPT got={got} want={ {k: want[k] for k in got} }")
    fam = manifest["coverage"]["family_common_nav_cash"]
    for r in ("KR", "US"):
        common = None
        for e in cfgs[r]["etfs"]:
            if e["id"] in series and cfgs[r]["primaryBenchmark"] in series:
                ok, _ = pair_schedule(series[e["id"]], series[cfgs[r]["primaryBenchmark"]], "nav")
                s = set(schedule_labels(ok))
                common = s if common is None else common & s
        if common is not None and len(common) != fam[r]["return_month_slots"]:
            problems.append(f"{r}:FAMILY_COMMON_COUNT {len(common)} != {fam[r]['return_month_slots']}")
    return {"ok": not problems, "problems": problems, **info}


def run(spec, prepared: Path, manifest: dict):
    cutoff = manifest["cutoff"]
    if cutoff != manifest["coverage"]["complete_month_cutoff"]:
        raise ValueError("CUTOFF_FIELDS_DISAGREE")
    cfgs = spec["nominatedSample"]
    series, errors = {}, {}
    ids = set()
    for r in ("KR", "US"):
        ids.add(cfgs[r]["primaryBenchmark"])
        for e in cfgs[r]["etfs"]:
            ids.add(e["id"])
            ids.update(e.get("secondary", []))
    for sid in sorted(ids):
        try:
            series[sid] = attach_tr(load_levels(prepared, sid, manifest, cutoff))
        except (ValueError, KeyError) as ex:
            errors[sid] = str(ex)
    out = {"studyId": spec["studyId"], "evidenceClass": spec["evidenceClass"], "cutoff": cutoff, "runtime": runtime_info(),
           "regions": {},
           "inputDiagnosticsPostLockNoThreshold": {k: {"maxAbsDailyLogNavChange": float(np.abs(np.diff(np.log(v["navLevel"]))).max()),
                                                       "onDate": v["dates"][int(np.abs(np.diff(np.log(v["navLevel"]))).argmax()) + 1]}
                                                   for k, v in series.items()},
           "labels": {"dividendTax": "EX_DATE_YIELD_HAIRCUT_APPROXIMATION", "terminalGainTax": "HYPOTHETICAL_FLAT_RATE_NOT_KOREAN_RESIDENT_TAX",
                      "sleeve80_20": "FIXED_POLICY_MONTH_END_REBALANCE_COST=ONE_WAY_BPS_X_TURNOVER_NOT_OPTIMIZED",
                      "usEvidence": "NAV_TR_ONLY_MARKET_CLOSE_BLOCKED", "iwb": "LARGE_MID_PROXY_NOT_EXACT_MSCI_USA",
                      "cashReinvestment": "EX_DATE_LEVEL_NOT_PAY_DATE", "pathStats": "GROSS_OF_EXECUTION_COST"}}
    pvals, pstat = {}, {}
    base_key = f"bps{spec['costScenarios']['baseOneWayBps']}_divtax0.0"  # primary inference is NET of the pre-specified base cost
    out["primaryInferenceScenario"] = base_key
    for region in ("KR", "US"):
        cfg = cfgs[region]
        bm = cfg["primaryBenchmark"]
        elig = [e["id"] for e in cfg["etfs"] if e["id"] in series and bm in series]
        prim = {i: pair_rows(series[i], series[bm], "nav") for i in elig}
        common = None
        for i in elig:
            s = {r[0] for r in prim[i][0]}
            common = s if common is None else common & s
        reg = {"benchmark": bm, "eligibleEtfs": elig, "etfs": {},
               "blocked": {e["id"]: errors.get(e["id"], errors.get(bm, "NO_INPUT")) for e in cfg["etfs"] if e["id"] not in elig}}
        pfull, pcom = {}, {}
        for e in cfg["etfs"]:
            i = e["id"]
            if i not in elig:
                reg["etfs"][i] = {"verdict": "SOURCE_BLOCKED"}
                pfull[i] = pcom[i] = None
                continue
            rows, info = prim[i]
            bounds = method_bounds(series[i]["segments"], series[i]["dates"][0])
            segs, crossing = method_segments_rows(rows, bounds)
            full = evaluate_rows(rows, spec)
            com = evaluate_rows([r for r in rows if r[0] in common], spec)
            cur = evaluate_rows(segs[-1]["rows"], spec)
            d = {"full": full, "common": com, "currentMethod": cur,
                 "methodSegments": [{"from": s["from"], "to": s["to"], "result": evaluate_rows(s["rows"], spec)} for s in segs],
                 "evidence": {"navPath": True, "marketPricePath": series[i]["px"] is not None and series[bm]["px"] is not None,
                              "marketPriceNote": "market close available" if series[i]["px"] is not None and series[bm]["px"] is not None
                              else "MARKET_CLOSE_BLOCKED: NAV-TR evidence only; execution cost is a scenario grid, not observed",
                              **info, "methodCrossingMonthsExcluded": crossing}}
            prow, _ = pair_rows(series[i], series[bm], "px")
            if prow:
                d["marketPricePath"] = evaluate_rows(prow, spec)
                if d["marketPricePath"].get("status") == "COMPUTED" and full.get("status") == "COMPUTED":
                    d["navMinusPriceMeanLogRel"] = full["scenarios"]["bps0_divtax0.0"]["mean"] - d["marketPricePath"]["scenarios"]["bps0_divtax0.0"]["mean"]
            d["secondaryControls"] = {}
            for ctrl in e.get("secondary", []):
                if ctrl in series:
                    crow, cinfo = pair_rows(series[i], series[ctrl], "nav")
                    d["secondaryControls"][ctrl] = {"descriptiveOnly": True, "result": evaluate_rows(crow, spec), **cinfo}
                else:
                    d["secondaryControls"][ctrl] = {"status": "SOURCE_BLOCKED", "reason": errors.get(ctrl, "NO_INPUT")}
            reg["etfs"][i] = d
            for tag, x, tgt in (("full", full, pfull), ("common", com, pcom)):
                sc = x.get("scenarios", {}).get(base_key) if x.get("status") == "COMPUTED" else None
                tgt[i] = sc["pOneSidedPos"] if sc else None
        hf, hc = holm(pfull), holm(pcom, pstat)
        for e in cfg["etfs"]:
            i = e["id"]
            pvals[i] = pcom[i]
            if i in elig:
                reg["etfs"][i]["holmFull"], reg["etfs"][i]["holmCommon"] = hf[i], hc[i]
                reg["etfs"][i].update(verdict(reg["etfs"][i], spec))
        reg["familySizeDesigned"] = spec["inference"]["primaryFamilies"][region]
        reg["familySizeHolm"] = len(cfg["etfs"])
        out["regions"][region] = reg
    out["auxiliaryHolm5"] = {"holm": holm(pvals), "status": {k: "UNMEASURED_P1" for k, p in pvals.items() if p is None}, "familySize": len(pvals)}
    return out


def verdict(d, spec) -> dict:
    f, c, cm = d["full"], d["common"], d["currentMethod"]
    if f.get("status") != "COMPUTED" or c.get("status") != "COMPUTED":
        return {"verdict": "SOURCE_BLOCKED", "evidenceTier": "NOT_EVALUABLE"}
    cs = spec["costScenarios"]
    base, high = f"bps{cs['baseOneWayBps']}_divtax0.0", f"bps{cs['highOneWayBps']}_divtax0.0"
    nf, nc, hi = f["scenarios"][base], c["scenarios"][base], c["scenarios"][high]
    cur_ok = cm.get("status") == "COMPUTED" and cm["scenarios"][base]["mean"] > 0
    if (cur_ok and c["inferenceEligible"] and d["holmCommon"] < spec["inference"]["alphaOneSided"]
            and nf["mean"] > 0 and nc["mean"] > 0 and hi["mean"] > 0):
        return {"verdict": "KEEP_FOR_PROSPECTIVE", "evidenceTier": "STATISTICALLY_SUPPORTED"}
    if nf["mean"] < 0 and nc["mean"] < 0 and nf["t"] <= -Z95:
        return {"verdict": "REJECT", "evidenceTier": "STATISTICALLY_NEGATIVE"}
    tier = "ECONOMICALLY_POSITIVE_UNCERTAIN_LIMITED_PROSPECTIVE_OBSERVATION" if nf["mean"] > 0 and nc["mean"] > 0 else "NOT_POSITIVE_UNCERTAIN"
    return {"verdict": "INCONCLUSIVE", "evidenceTier": tier}


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=float)


REPO = "jaehojung1879-netizen/Investment"
APPROVAL_PATH = "research/iar_etf_v1/approval/approval.json"
LOCK_REF = "refs/tags/iar-etf-v1-execution-lock"
CODE_FILES = ("research/iar_etf_v1/iar_etf_v1.py", "research/iar_etf_v1_sources/prepare_daily_sources.py")


def gh_api(method: str, path: str, fields: dict | None = None):
    cmd = ["gh", "api", "-X", method, path]
    for k, v in (fields or {}).items():
        cmd += ["-f", f"{k}={v}"]
    return json.loads(subprocess.check_output(cmd, text=True) or "null")


def head_sha(root: Path) -> str:
    return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()


def verify_approval_commit(head: str, reviewed: str, approval_bytes: bytes, api=None) -> None:
    """Fixed repo and path. HEAD = owner-signed child of the reviewed SHA changing ONLY approval.json, and the
    approval bytes that were read equal the bytes committed at that path."""
    api = api or gh_api
    c = api("GET", f"repos/{REPO}/commits/{head}")
    owner = REPO.split("/")[0]
    ok = (c["author"] and c["author"]["login"] == owner and c["commit"]["verification"]["verified"]
          and [p["sha"] for p in c["parents"]] == [reviewed] and [f["filename"] for f in c["files"]] == [APPROVAL_PATH])
    if not ok:
        raise SystemExit("APPROVAL_COMMIT_NOT_TRUSTED")
    blob = api("GET", f"repos/{REPO}/contents/{APPROVAL_PATH}?ref={head}")
    if base64.b64decode(blob["content"]) != approval_bytes:
        raise SystemExit("APPROVAL_BYTES_NOT_THE_COMMITTED_BYTES")


def acquire_lock(head: str, api=None) -> None:
    """ONE study-wide ref, created absent-conditionally (a second creation fails server-side)."""
    api = api or gh_api
    if api("GET", f"repos/{REPO}/git/matching-refs/tags/iar-etf-v1-execution-lock"):
        raise SystemExit("LOCK_ALREADY_EXISTS")
    api("POST", f"repos/{REPO}/git/refs", {"ref": LOCK_REF, "sha": head})


def execute_gate(spec_path: Path, source_manifest: Path, approval: Path, out: Path, root: Path) -> dict:
    """Before anything is read or computed: result absent, fixed approval path, spec/manifest/code/runtime pins."""
    if out.exists():
        raise SystemExit("RESULT_ALREADY_EXISTS")
    if approval.resolve() != (root / APPROVAL_PATH).resolve() or not approval.exists():
        raise SystemExit("APPROVAL_FILE_NOT_AT_FIXED_PATH")
    ap = json.loads(approval.read_text())
    if (ap.get("studyId") != "iar-etf-v1" or ap.get("specSha256") != sha256(spec_path)
            or ap.get("sourceManifestSha256") != sha256(source_manifest)):
        raise SystemExit("APPROVAL_DOES_NOT_MATCH_SPEC_OR_SOURCE_MANIFEST")
    for f in CODE_FILES:
        if ap.get("codeSha256", {}).get(f) != sha256(root / f):
            raise SystemExit(f"APPROVAL_DOES_NOT_MATCH_CODE:{f}")
    if ap.get("runtime") != runtime_info():
        raise SystemExit("APPROVAL_DOES_NOT_MATCH_RUNTIME")
    return json.loads(source_manifest.read_text())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--source-manifest", required=True)
    ap.add_argument("--prepared-dir", required=True)
    ap.add_argument("--approval")
    ap.add_argument("--out")
    ap.add_argument("--root", default=".")
    ap.add_argument("--preflight", action="store_true", help="read/hash every input and check the receipt schedule; no return, no approval needed")
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args(argv)
    spec_path = Path(a.spec)
    spec = json.loads(spec_path.read_text())
    if a.preflight and not a.execute:
        rep = preflight(spec, Path(a.prepared_dir), json.loads(Path(a.source_manifest).read_text()))
        print(canon(rep))
        raise SystemExit(0 if rep["ok"] else 1)
    if not a.execute:
        raise SystemExit("REFUSED: no performance is computed without --execute and an approval file")
    root, out = Path(a.root), Path(a.out)
    manifest = execute_gate(spec_path, Path(a.source_manifest), Path(a.approval or ""), out, root)
    approval_bytes = Path(a.approval).read_bytes()
    approval = json.loads(approval_bytes)
    head = head_sha(root)
    verify_approval_commit(head, approval.get("reviewedSha", ""), approval_bytes)
    rep = preflight(spec, Path(a.prepared_dir), manifest)
    if not rep["ok"]:
        raise SystemExit("PREFLIGHT_FAILED_BEFORE_LOCK:" + canon(rep["problems"]))
    acquire_lock(head)
    try:
        res = run(spec, Path(a.prepared_dir), manifest)
        res["inputs"] = {"approvalCommit": head, "reviewedSha": approval["reviewedSha"], "specSha256": sha256(spec_path),
                         "sourceManifestSha256": sha256(Path(a.source_manifest)), "preflightFunds": rep["funds"]}
        out.write_text(canon(res), encoding="utf-8")
    except BaseException as ex:  # the study is consumed; keep the failure beside the result path
        out.with_suffix(".failure.json").write_text(canon({"failure": type(ex).__name__, "message": str(ex)}), encoding="utf-8")
        raise
    print(sha256(out))


if __name__ == "__main__":
    sys.exit(main())
