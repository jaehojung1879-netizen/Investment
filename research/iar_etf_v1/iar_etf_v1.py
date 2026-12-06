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


def holm(ps: dict[str, float | None]) -> dict[str, float | None]:
    items = sorted(((p, k) for k, p in ps.items() if p is not None))
    out: dict[str, float | None] = {k: None for k in ps}
    run, m = 0.0, len(items)
    for i, (p, k) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def load_prepared(prep: Path, sym: str, manifest: dict, cutoff: str) -> dict:
    """Daily levels+cash (Stage A canonical files, hash-verified) -> daily total-return indices.

    nav path: nav_ex_cash with cash reinvested at the ex-date NAV. px path: market_close the same way,
    only when every session carries a close (otherwise None: no market-price evidence is invented).
    """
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

    def tri(level):
        g = np.ones(len(level))
        g[1:] = (level[1:] + cash[1:]) / level[:-1]
        return np.cumprod(g)
    return {"dates": dates, "nav": tri(nav), "px": tri(px) if px is not None else None,
            "navLevel": nav, "cash": cash, "idx": idx, "segments": manifest["products"].get(sym, {}).get("methodSegments", [])}


def month_ends(dates):
    last = {}
    for d in dates:
        last[d[:7]] = d
    return last


def pair_rows(a: dict, b: dict, path: str = "nav", restrict: set | None = None):
    """Monthly rows on the ACTUAL last session both funds share; a month whose shared last session is not
    each fund's own last session of that month is excluded and counted (never silently re-dated)."""
    if path == "px" and (a["px"] is None or b["px"] is None):
        return [], {"sessionMismatchMonths": 0}
    common = sorted(set(a["dates"]) & set(b["dates"]))
    la, lb, lc = month_ends(a["dates"]), month_ends(b["dates"]), month_ends(common)
    ok, mism = {}, 0
    for mo, d in lc.items():
        if la[mo] == d and lb[mo] == d:
            ok[mo] = d
        else:
            mism += 1
    rows = []
    for mo in sorted(ok):
        pm = _prev(mo)
        if pm not in ok or (restrict is not None and (mo not in restrict or pm not in restrict)):
            continue
        d0, d1 = ok[pm], ok[mo]
        ra = np.log(a[path][a["idx"][d1]] / a[path][a["idx"][d0]])
        rb = np.log(b[path][b["idx"][d1]] / b[path][b["idx"][d0]])
        def dy(x):
            lo, hi = x["idx"][d0], x["idx"][d1]
            return float(x["cash"][lo + 1:hi + 1].sum() / x["navLevel"][lo])
        rows.append((mo, d0, d1, ra, rb, dy(a), dy(b)))
    return rows, {"sessionMismatchMonths": mism}


def _prev(m: str) -> str:
    y, mo = map(int, m.split("-"))
    mo -= 1
    if mo == 0:
        y, mo = y - 1, 12
    return f"{y:04d}-{mo:02d}"


def method_split(rows, segments, first_session):
    """Rows crossing a method boundary are attributed to neither segment; current method = after the last boundary."""
    bounds = sorted(s["from"] for s in segments if s["from"] > first_session)
    cross = [r for r in rows if any(r[1] < b <= r[2] for b in bounds)]
    cur = [r for r in rows if not bounds or r[1] >= bounds[-1]]
    return cur, len(cross)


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


def evaluate_rows(rows, spec):
    inf = spec["inference"]["bootstrap"]
    if len(rows) < spec["abstention"]["minOperatedMonthsForVerdict"]["value"]:
        return {"status": "SOURCE_BLOCKED", "reason": "BELOW_MIN_OPERATED_MONTHS", "months": len(rows)}
    re_, rb_ = np.array([r[3] for r in rows]), np.array([r[4] for r in rows])
    de_, db_ = np.array([r[5] for r in rows]), np.array([r[6] for r in rows])
    res = {"status": "COMPUTED", "months": len(rows), "first": rows[0][2], "last": rows[-1][2], "scenarios": {}}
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


def run(spec, prepared: Path, manifest: dict):
    cutoff = manifest["complete_month_cutoff"]
    series, errors = {}, {}
    cfgs = spec["nominatedSample"]
    ids = {e["id"] for r in ("KR", "US") for e in cfgs[r]["etfs"]} | {cfgs["KR"]["primaryBenchmark"], cfgs["US"]["primaryBenchmark"]}
    for sid in ids:
        try:
            series[sid] = load_prepared(prepared, sid, manifest, cutoff)
        except (ValueError, KeyError) as ex:
            errors[sid] = str(ex)
    out = {"studyId": spec["studyId"], "evidenceClass": spec["evidenceClass"], "cutoff": cutoff, "regions": {}}
    for region in ("KR", "US"):
        cfg = cfgs[region]
        bm = cfg["primaryBenchmark"]
        elig = [e["id"] for e in cfg["etfs"] if e["id"] in series and bm in series]
        paths = {i: {p: pair_rows(series[i], series[bm], p) for p in ("nav", "px")} for i in elig}
        common = None
        for i in elig:
            ms = {r[0] for r in paths[i]["nav"][0]}
            common = ms if common is None else common & ms
        reg = {"benchmark": bm, "eligibleEtfs": elig,
               "blocked": {e["id"]: errors.get(e["id"], errors.get(bm, "NO_INPUT")) for e in cfg["etfs"] if e["id"] not in elig},
               "etfs": {}}
        pfull, pcom = {}, {}
        for i in elig:
            rows, info = paths[i]["nav"]
            cur, crossing = method_split(rows, series[i]["segments"], series[i]["dates"][0])
            full = evaluate_rows(rows, spec)
            com = evaluate_rows([r for r in rows if r[0] in common and _prev(r[0]) in common], spec)
            curr = evaluate_rows(cur, spec)
            d = {"full": full, "common": com, "currentMethod": curr,
                 "evidence": {"navPath": True, "marketPricePath": series[i]["px"] is not None and series[bm]["px"] is not None,
                              "marketPriceNote": "market close available" if series[i]["px"] is not None and series[bm]["px"] is not None else "MARKET_CLOSE_BLOCKED: NAV-TR evidence only; execution cost is a scenario grid, not observed",
                              **info, "methodCrossingMonthsExcludedFromCurrent": crossing},
                 "month_ends": {"first": rows[0][2] if rows else None, "last": rows[-1][2] if rows else None}}
            prow, pinfo = paths[i]["px"]
            if prow:
                px_stats = evaluate_rows(prow, spec)
                d["marketPricePath"] = px_stats
                if px_stats.get("status") == "COMPUTED" and full.get("status") == "COMPUTED":
                    d["navMinusPriceMeanLogRel"] = full["scenarios"]["bps0_divtax0.0"]["mean"] - px_stats["scenarios"]["bps0_divtax0.0"]["mean"]
            reg["etfs"][i] = d
            for tag, x in (("full", full), ("common", com)):
                sc = x.get("scenarios", {}).get("bps0_divtax0.0")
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
    cm = d["currentMethod"]
    cur_ok = cm.get("status") == "COMPUTED" and cm["scenarios"][key]["mean"] > 0
    if (cur_ok and d["holmCommon"] is not None and d["holmCommon"] < spec["inference"]["alphaOneSided"]
            and nf["mean"] > 0 and nc["mean"] > 0 and hi["mean"] > 0):
        return "KEEP_FOR_PROSPECTIVE"
    if nf["mean"] < 0 and nc["mean"] < 0 and f["scenarios"][key]["t"] <= -Z95:
        return "REJECT"
    return "INCONCLUSIVE"


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=float)


CODE_FILES = ("research/iar_etf_v1/iar_etf_v1.py", "research/iar_etf_v1_sources/prepare_daily_sources.py")


def execute_gate(spec_path: Path, source_manifest: Path, approval: Path, out: Path, root: Path):
    """Verifies approval BEFORE any return is computed: spec, daily source manifest and the conversion code."""
    if out.exists():
        raise SystemExit("RESULT_ALREADY_EXISTS")
    if not approval.exists():
        raise SystemExit("NO_APPROVAL_FILE")
    ap = json.loads(approval.read_text())
    if (ap.get("studyId") != "iar-etf-v1" or ap.get("specSha256") != sha256(spec_path)
            or ap.get("sourceManifestSha256") != sha256(source_manifest)):
        raise SystemExit("APPROVAL_DOES_NOT_MATCH_SPEC_OR_SOURCE_MANIFEST")
    pinned = ap.get("codeSha256", {})
    for f in CODE_FILES:
        if pinned.get(f) != sha256(root / f):
            raise SystemExit(f"APPROVAL_DOES_NOT_MATCH_CODE:{f}")
    return json.loads(source_manifest.read_text())


LOCK_PREFIX = "refs/tags/iar-etf-v1-execution-lock"
APPROVAL_PATH = "research/iar_etf_v1/approval/approval.json"


def gh_api(method: str, path: str, fields: dict | None = None):
    cmd = ["gh", "api", "-X", method, path]
    for k, v in (fields or {}).items():
        cmd += ["-f", f"{k}={v}"]
    return json.loads(subprocess.check_output(cmd, text=True) or "null")


def head_sha(root: Path) -> str:
    return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()


def verify_approval_commit(repo: str, head: str, reviewed: str, api=None) -> None:
    """HEAD must be the owner-signed commit that adds ONLY approval.json on top of the reviewed SHA."""
    api = api or gh_api
    c = api("GET", f"repos/{repo}/commits/{head}")
    owner = repo.split("/")[0]
    ok = (c["author"] and c["author"]["login"] == owner and c["commit"]["verification"]["verified"]
          and [p["sha"] for p in c["parents"]] == [reviewed] and [f["filename"] for f in c["files"]] == [APPROVAL_PATH])
    if not ok:
        raise SystemExit("APPROVAL_COMMIT_NOT_TRUSTED")


def acquire_lock(repo: str, head: str, spec_sha: str, api=None) -> str:
    """Absent-conditional, study-wide: any existing ref under the prefix (any spec) refuses; a later failure consumes the study."""
    api = api or gh_api
    if api("GET", f"repos/{repo}/git/matching-refs/tags/iar-etf-v1-execution-lock"):
        raise SystemExit("LOCK_ALREADY_EXISTS")
    for ref in (LOCK_PREFIX, f"{LOCK_PREFIX}-{spec_sha}"):
        api("POST", f"repos/{repo}/git/refs", {"ref": ref, "sha": head})
    return ref


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--source-manifest", required=True)
    ap.add_argument("--prepared-dir", required=True)
    ap.add_argument("--approval")
    ap.add_argument("--out")
    ap.add_argument("--root", default=".")
    ap.add_argument("--repo", help="owner/name; required with --execute for approval-commit and lock checks")
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args(argv)
    if not a.execute:
        raise SystemExit("REFUSED: no performance is computed without --execute and an approval file")
    spec_path = Path(a.spec)
    manifest = execute_gate(spec_path, Path(a.source_manifest), Path(a.approval or ""), Path(a.out), Path(a.root))
    if not a.repo:
        raise SystemExit("REFUSED: --repo required")
    approval = json.loads(Path(a.approval).read_text())
    head = head_sha(Path(a.root))
    verify_approval_commit(a.repo, head, approval.get("reviewedSha", ""))
    acquire_lock(a.repo, head, sha256(spec_path))
    res = run(json.loads(spec_path.read_text()), Path(a.prepared_dir), manifest)
    res["inputs"] = {"approvalCommit": head, "reviewedSha": approval["reviewedSha"], "specSha256": sha256(spec_path), "sourceManifestSha256": sha256(Path(a.source_manifest))}
    Path(a.out).write_text(canon(res), encoding="utf-8")
    print(sha256(Path(a.out)))


if __name__ == "__main__":
    sys.exit(main())
