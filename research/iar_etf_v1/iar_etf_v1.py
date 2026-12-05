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


def holm(ps: dict[str, float | None]) -> dict[str, float | None]:
    items = sorted(((p, k) for k, p in ps.items() if p is not None))
    out: dict[str, float | None] = {k: None for k in ps}
    run, m = 0.0, len(items)
    for i, (p, k) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def load_series(path: Path) -> dict:
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    months = [r["month_end"][:7] for r in rows]
    if len(set(months)) != len(months) or months != sorted(months):
        raise ValueError("DUPLICATE_OR_UNSORTED_MONTH")
    for a, b in zip(months, months[1:]):
        ya, ma = map(int, a.split("-"))
        yb, mb = map(int, b.split("-"))
        if (yb * 12 + mb) - (ya * 12 + ma) != 1:
            raise ValueError("MONTH_GAP")
    if any(r.get("operated", "1") != "1" for r in rows):
        raise ValueError("NON_OPERATED_MONTH_PRESENT")

    def col(name):
        return np.array([float(r[name]) if r.get(name) not in (None, "") else np.nan for r in rows])
    return {"months": months, "nav": col("nav_tr"), "px": col("px_tr"), "div": col("div_yield"), "fx": col("fx")}


def monthly_log(nav: np.ndarray) -> np.ndarray:
    return np.diff(np.log(nav))


def align(a: dict, b: dict, restrict: set | None = None):
    common = [m for m in a["months"] if m in set(b["months"]) and (restrict is None or m in restrict)]
    ia = {m: i for i, m in enumerate(a["months"])}
    ib = {m: i for i, m in enumerate(b["months"])}
    ret = []
    for m in common[1:]:  # return for month m needs previous month in both and adjacency
        pm = _prev(m)
        if pm in ia and pm in ib and pm in common:
            ret.append((m, np.log(a["nav"][ia[m]] / a["nav"][ia[pm]]), np.log(b["nav"][ib[m]] / b["nav"][ib[pm]]),
                        a["div"][ia[m]], b["div"][ib[m]]))
    return ret


def _prev(m: str) -> str:
    y, mo = map(int, m.split("-"))
    mo -= 1
    if mo == 0:
        y, mo = y - 1, 12
    return f"{y:04d}-{mo:02d}"


def net_log(ret_etf, ret_bm, bps_etf, bps_bm, div_etf=None, div_bm=None, tax=0.0):
    """Monthly log-return arrays after dividend-tax drag; cost applied by window helper."""
    e, b = ret_etf.copy(), ret_bm.copy()
    if tax and div_etf is not None:
        e = e + np.log1p(-tax * np.nan_to_num(div_etf))
        b = b + np.log1p(-tax * np.nan_to_num(div_bm))
    return e, b


def window_cost(bps_etf: float, bps_bm: float) -> float:
    return 2 * (math.log1p(-bps_etf / 1e4) - math.log1p(-bps_bm / 1e4))


def rel_stats(rel: np.ndarray, window_cost_log: float, block: int, reps: int, seed: int) -> dict:
    n = len(rel)
    adj = rel.copy()
    if n:
        adj = adj + window_cost_log / n  # whole-window cost spread evenly: mean shifts by cost/n
    s = nw_mean(adj)
    s["bootCI95"] = block_ci(adj, block, reps, seed)
    if n >= 2:
        sd = float(adj.std(ddof=1))
        s["informationRatioAnn"] = float(adj.mean() / sd * math.sqrt(12)) if sd > 0 else None
        w = np.exp(np.cumsum(adj))
        peak = np.maximum.accumulate(np.concatenate([[1.0], w]))[1:]
        dd = w / peak - 1
        s["relativeMDD"] = float(dd.min())
        under, longest = 0, 0
        for v in dd:
            under = under + 1 if v < 0 else 0
            longest = max(longest, under)
        s["longestUnderperformanceMonths"] = longest
        s["cumulativeLogRel"] = float(adj.sum())
        s["annualizedLogRel"] = float(adj.mean() * 12)
    return s


def horizons(rel: np.ndarray, hs) -> dict:
    out = {}
    n = len(rel)
    cs = np.concatenate([[0.0], np.cumsum(rel)])
    for h in hs:
        if n < h:
            out[str(h)] = {"status": "NOT_ENOUGH_MONTHS", "months": n}
            continue
        roll = cs[h:] - cs[:-h]
        nonov = np.array([cs[i + h] - cs[i] for i in range(0, n - h + 1, h)])
        out[str(h)] = {"rollingN": len(roll), "rollingWinRate": float((roll > 0).mean()),
                       "rollingAnnualizedWorst": float(roll.min() * 12 / h),
                       "nonOverlappingN": len(nonov), "nonOverlappingWinRate": float((nonov > 0).mean())}
    return out


def terminal_tax(logw: float, rate: float) -> float:
    w = math.exp(logw)
    return math.log(w - rate * max(w - 1, 0)) if rate else logw


def evaluate_etf(etf, bm, spec, months_restrict=None):
    inf = spec["inference"]["bootstrap"]
    rows = align(etf, bm, months_restrict)
    if len(rows) < spec["abstention"]["minOperatedMonthsForVerdict"]["value"]:
        return {"status": "SOURCE_BLOCKED", "reason": "BELOW_MIN_OPERATED_MONTHS", "months": len(rows)}
    re_, rb_ = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
    de_, db_ = np.array([r[3] for r in rows]), np.array([r[4] for r in rows])
    res = {"status": "COMPUTED", "months": len(rows), "first": rows[0][0], "last": rows[-1][0], "scenarios": {}}
    for bps in spec["costScenarios"]["oneWayExecutionBps"]["grid"]:
        for tax in spec["costScenarios"]["dividendTaxRate"]["grid"]:
            key = f"bps{bps}_divtax{tax}"
            if tax and (np.isnan(de_).any() or np.isnan(db_).any()):
                res["scenarios"][key] = {"status": "ABSTAIN_NO_DIV_YIELD"}
                continue
            e, b = net_log(re_, rb_, bps, bps, de_, db_, tax)
            sc = rel_stats(e - b, window_cost(bps, 0), inf["blockMonths"], inf["replicates"], inf["seed"])
            sc["cagrDiff"] = float(math.exp(12 * (e.mean() + window_cost(bps, 0) / len(e))) - math.exp(12 * b.mean()))
            sc["terminalGainTax"] = {str(r): terminal_tax(float((e - b).sum()), r) for r in spec["costScenarios"]["terminalGainTaxRate"]["grid"]}
            res["scenarios"][key] = sc
    rel0 = re_ - rb_
    res["horizons"] = horizons(rel0, spec["horizonsMonths"])
    base = res["scenarios"]["bps0_divtax0.0"]
    res["worst3y5y"] = {str(h): (float(min(np.convolve(rel0, np.ones(h), "valid")) * 12 / h) if len(rel0) >= h else None) for h in (36, 60)}
    res["breakEvenOneWayBps"] = break_even_bps(rel0)
    mu, se = base["mean"], base["se"]
    res["gabShrinkage"] = shrink(mu, se, spec["priors"]["gabShrinkage"])
    res["sleeve80_20"] = sleeve(re_, rb_, spec)
    return res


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
    wt, bps = spec["auxiliarySleeve"]["sleeveWeight"], spec["costScenarios"]["oneWayExecutionBps"]["grid"][2]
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


def run(spec, inputs: Path, manifest: dict | None, require_receipts: bool):
    series, errors = {}, {}
    ids = [e["id"] for r in ("KR", "US") for e in spec["nominatedSample"][r]["etfs"]]
    benches = {spec["nominatedSample"]["KR"]["primaryBenchmark"], spec["nominatedSample"]["US"]["primaryBenchmark"]}
    for sid in set(ids) | benches:
        p = inputs / f"{sid}.csv"
        if not p.exists():
            errors[sid] = "NO_INPUT_FILE"
            continue
        if require_receipts:
            ent = (manifest or {}).get(sid)
            if not ent or ent.get("sha256") != sha256(p):
                errors[sid] = "SHA256_MISMATCH_OR_NO_RECEIPT"
                continue
        try:
            series[sid] = load_series(p)
        except ValueError as ex:
            errors[sid] = str(ex)
    out = {"studyId": spec["studyId"], "evidenceClass": spec["evidenceClass"], "regions": {}}
    for region in ("KR", "US"):
        cfg = spec["nominatedSample"][region]
        bm = cfg["primaryBenchmark"]
        elig = [e["id"] for e in cfg["etfs"] if e["id"] in series and bm in series and e["id"] not in errors and bm not in errors]
        common = None
        for i in elig:
            s = set(series[i]["months"]) & set(series[bm]["months"])
            common = s if common is None else common & s
        reg = {"benchmark": bm, "eligibleEtfs": elig, "blocked": {e["id"]: errors.get(e["id"], errors.get(bm, "NO_INPUT")) for e in cfg["etfs"] if e["id"] not in elig}, "etfs": {}}
        pfull, pcom = {}, {}
        for i in elig:
            full = evaluate_etf(series[i], series[bm], spec)
            com = evaluate_etf(series[i], series[bm], spec, common)
            reg["etfs"][i] = {"full": full, "common": com}
            for tag, d in (("full", full), ("common", com)):
                sc = d.get("scenarios", {}).get("bps0_divtax0.0")
                (pfull if tag == "full" else pcom)[i] = sc["pOneSidedPos"] if sc else None
        hf, hc = holm(pfull), holm(pcom)
        for i in elig:
            reg["etfs"][i]["holmFull"], reg["etfs"][i]["holmCommon"] = hf[i], hc[i]
            reg["etfs"][i]["verdict"] = verdict(reg["etfs"][i], spec)
        for e in cfg["etfs"]:
            if e["id"] not in elig:
                reg["etfs"][e["id"]] = {"verdict": "SOURCE_BLOCKED"}
        reg["familySizeDesigned"] = spec["inference"]["primaryFamilies"][region]
        reg["familySizeEvaluated"] = len(elig)
        out["regions"][region] = reg
    aux = {}
    for r in out["regions"].values():
        for i, d in r["etfs"].items():
            sc = d.get("common", {}).get("scenarios", {}).get("bps0_divtax0.0") if "common" in d else None
            aux[i] = sc["pOneSidedPos"] if sc else None
    out["auxiliaryHolm5"] = holm(aux)
    return out


def verdict(d, spec) -> str:
    f, c = d["full"], d["common"]
    if f.get("status") != "COMPUTED" or c.get("status") != "COMPUTED":
        return "SOURCE_BLOCKED"
    key = "bps5_divtax0.0"  # base point; high-cost point checked below
    nf, nc = f["scenarios"][key], c["scenarios"][key]
    hi = c["scenarios"]["bps25_divtax0.0"]
    if (d["holmCommon"] is not None and d["holmCommon"] < spec["inference"]["alphaOneSided"]
            and nf["mean"] > 0 and nc["mean"] > 0 and hi["mean"] > 0):
        return "KEEP_FOR_PROSPECTIVE"
    if nf["mean"] < 0 and nc["mean"] < 0 and f["scenarios"][key]["t"] <= -Z95:
        return "REJECT"
    return "INCONCLUSIVE"


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=float)


def execute_gate(spec_path: Path, inputs: Path, approval: Path, out: Path):
    if out.exists():
        raise SystemExit("RESULT_ALREADY_EXISTS")
    if not approval.exists():
        raise SystemExit("NO_APPROVAL_FILE")
    ap = json.loads(approval.read_text())
    man = inputs / "MANIFEST.json"
    if not man.exists():
        raise SystemExit("NO_MANIFEST")
    if ap.get("studyId") != "iar-etf-v1" or ap.get("specSha256") != sha256(spec_path) or ap.get("manifestSha256") != sha256(man):
        raise SystemExit("APPROVAL_DOES_NOT_MATCH_SPEC_OR_MANIFEST")
    return json.loads(man.read_text())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--approval")
    ap.add_argument("--out")
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args(argv)
    if not a.execute:
        raise SystemExit("REFUSED: no performance is computed without --execute and an approval file")
    spec_path = Path(a.spec)
    manifest = execute_gate(spec_path, Path(a.inputs), Path(a.approval or ""), Path(a.out))
    res = run(json.loads(spec_path.read_text()), Path(a.inputs), manifest, True)
    Path(a.out).write_text(canon(res), encoding="utf-8")
    print(sha256(Path(a.out)))


if __name__ == "__main__":
    sys.exit(main())
