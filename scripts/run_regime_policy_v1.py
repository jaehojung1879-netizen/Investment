"""regime-policy-v1 runner.

  validate   (default) the committed spec equals the module protocol, and an invented market runs end to end. No real value is read.
  readiness  observation DATES and file presence only: which inputs exist, for which windows. No value is read.
  execute    --market KR|US --approval-comment <id>. The order is fixed and every step before the lock reads no value:
             1. authorization: the committed docs/research-program/authorizations/regime-policy-v1.json (bytes equal to HEAD) pins this spec's
                protocolSha256 and the sha256 of every harness file (each equal to HEAD), names the market, and the repository owner's GitHub comment
                <id> (author_association OWNER, posted directly, not through a GitHub app such as Claude or Codex, which write under the owner's
                account) quotes that file's sha256. No committed result or marker for the market.
             2. lock state: no ref under refs/tags/regime-policy-v1-execution-lock-<MARKET> (a tag lock taken by any other executor
                still refuses) and HEAD exists on GitHub; the authorization names the execution branch.
             3. pre-lock source check, values never read: KR committed inputs equal their pinned sha256; US vendor identity probes. A failing REQUIRED
                source stops here with nothing spent; a failing OPTIONAL instrument is NOT_TESTED for that instrument only.
             4. the lock = the marker: <MARKET>-execution-started.json created exclusively, committed alone on the authorized HEAD and pushed
                to the execution branch with --force-with-lease=<branch>:<HEAD> (one compare-and-swap on GitHub: of two runs from one tip
                exactly one succeeds). The cloud sandbox may push only its own branch (POST /git/refs and tag pushes answer 403), so this
                is the durable, exclusive lock it can take. `claim_branch_lock`.
             5. the first value. Any failure after the lock is written as <MARKET>-failure.json and consumes that market.
             Markets are independent: one market's lock, source failure or result never touches the other.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import kr_market_risk_anatomy as M  # noqa: E402
from pipeline import kr_market_risk_anatomy_analysis as AN  # noqa: E402
from pipeline import kr_market_risk_model as K  # noqa: E402
from pipeline import kr_market_risk_source_parse as P  # noqa: E402
from pipeline import kr_market_risk_sources as S  # noqa: E402
from pipeline import regime_policy_v1 as R  # noqa: E402
from pipeline import rp1_c1_us_exposure as U  # noqa: E402

SPEC_PATH = ROOT / "docs" / "research-program" / "proposals" / "regime-policy-v1.json"
AUTH_PATH = ROOT / "docs" / "research-program" / "authorizations" / "regime-policy-v1.json"
RESULT_DIR = ROOT / "docs" / "research-program" / "results" / "regime-policy-v1"
REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "jaehojung1879-netizen/Investment")
LOCK_PREFIX = "refs/tags/regime-policy-v1-execution-lock"
HARNESS_FILES = ("pipeline/regime_policy_v1.py", "scripts/run_regime_policy_v1.py", "docs/research-program/proposals/regime-policy-v1.json")
KR_SNAPSHOT = ROOT / "data" / "kr-market-risk-anatomy-v1" / "sources"
KODEX_TR = ROOT / "docs" / "audits" / "kr-alpha-atlas-phase-c-integrity" / "benchmark-reconciliation-corrected.json"
BOK = ROOT / "data" / "bok-policy-rates.json"
US_SEALED_RESULT = ROOT / "docs" / "research-program" / "results" / "rp1-c1-us-exposure-formal-20261024" / "payload"


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_spec():
    spec = json.loads(SPEC_PATH.read_text())
    if spec["protocol"] != json.loads(json.dumps(R.protocol())):
        raise SystemExit("SPEC_DIFFERS_FROM_MODULE_PROTOCOL")
    if spec["protocolSha256"] != R.canonical_sha(spec["protocol"]):
        raise SystemExit("PROTOCOL_DIGEST_MISMATCH")
    return spec


# --------------------------------------------------------------------------------------------------------------------------------- validate
def synthetic_world(seed=20261207):
    rng = np.random.default_rng(seed)
    days = M.kr_sessions("2004-01-01", "2012-12-31")
    r = rng.normal(0.0004, 0.011, len(days))
    r[600:680] -= 0.012
    r[680:720] += 0.012
    close = pd.Series(100 * np.cumprod(1 + r), index=days)
    states = pd.DataFrame({"fast": K.fast_states(close)["fast"], "slow": (rng.random(len(days)) < 0.3).astype(float),
                           "transition": (rng.random(len(days)) < 0.25).astype(float)}, index=days)
    schedule = K.decision_schedule(days, str(days[260].date()), str(days[-1].date()))
    first = schedule["executionDate"].iloc[0]
    rets = pd.DataFrame({"MKT": close.pct_change(), "DEF": rng.normal(0.0002, 0.006, len(days)), "SAT": r * 1.2}, index=days)
    rets.loc[rets.index[:900], "DEF"] = np.nan
    inputs = {"states": states, "signal_close": close, "schedule": schedule, "returns": rets[rets.index >= first], "income": None,
              "cash_returns": pd.Series(0.0001, index=days), "ref_close": close[close.index >= first],
              "forward_worst": M.forward_targets(close, K.FALSE_ALARM_HORIZON)["forwardWorstLoss"]}
    config = {"market": "MKT", "defensive": ["DEF"], "satellite": "SAT", "costs": {a: (0.0008, 0.00083) for a in ("MKT", "DEF", "SAT")},
              "taxScenarios": {"PRE_TAX": {"gains": 0.0, "income": 0.0, "cash": 0.0}}}
    return inputs, config


def validate():
    spec = load_spec()
    inputs, config = synthetic_world()
    out = R.run_market(inputs, config)
    print(json.dumps({"status": "VALID", "protocolSha256": spec["protocolSha256"], "syntheticArms": len(out["arms"]),
                      "syntheticClasses": sorted({a["classification"]["class"] for a in out["arms"].values()}), "realValuesRead": 0}))


# --------------------------------------------------------------------------------------------------------------------------------- readiness
def _dates_only(path):
    with open(path, newline="") as stream:
        reader = csv.reader(stream)
        next(reader)
        return [row[0] for row in reader]


def readiness():
    spec = load_spec()
    out = {"protocolSha256": spec["protocolSha256"], "realValuesRead": 0, "KR": {}, "US": {}}
    for sid in ("FDR_KS200", "FRED_VIXCLS", "FRED_DGS10", "FRED_DGS3MO"):
        d = _dates_only(KR_SNAPSHOT / sid / "normalized.csv")
        out["KR"][sid] = {"first": d[0], "last": d[-1], "rows": len(d)}
    kodex = json.loads(KODEX_TR.read_text())
    dates = [q["date"] for q in kodex["correctedBenchmarkQuotes"]]
    out["KR"]["KODEX200_OFFICIAL_TR"] = {"first": dates[0], "last": dates[-1], "rows": len(dates), "distributions": len(kodex["distributions"])}
    out["KR"]["BOK_POLICY_RATE_PROXY"] = {"present": BOK.exists()}
    out["KR"]["defensiveAndSatellite"] = "NOT_TESTED_NO_VERIFIED_KR_ETF_DISTRIBUTION_SOURCE"
    out["US"]["sealedFredInputs"] = "reuse the KR snapshot bytes the sealed US C1 reused (DGS10, DGS3MO, VIXCLS)"
    out["US"]["acquireInActions"] = list(spec["markets"]["US"]["acquire"])
    out["status"] = "KR_READY_US_ACQUISITION_IN_ACTIONS"
    print(json.dumps(out, ensure_ascii=False, indent=1))


# --------------------------------------------------------------------------------------------------------------------------------- execute
ACKNOWLEDGMENTS = ("oneExecutionPerMarket", "anyFailureAfterTheLockConsumesThatMarket", "developmentEvidenceNotValidation",
                   "noProductionLedgerOrWeightChange")


def _git(args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def gh_call(method, full_path, payload=None):
    """(status, body) for one GitHub REST call through the authenticated `gh` CLI. `full_path` starts at "repos/"."""
    cmd = ["gh", "api", "-i", "-X", method, full_path]
    if payload is not None:
        cmd += ["--input", "-"]
    run = subprocess.run(cmd, input=json.dumps(payload).encode() if payload is not None else None, capture_output=True)
    head, _, body = run.stdout.decode(errors="replace").replace("\r\n", "\n").partition("\n\n")
    try:
        status = int(head.split("\n", 1)[0].split()[1])
    except (IndexError, ValueError):
        return 0, {"error": run.stderr.decode(errors="replace")[:200]}
    try:
        return status, json.loads(body or "{}")
    except ValueError:
        return status, {}


def gh_api(method, path, payload=None):
    """Same call with a path relative to this repository (e.g. "/git/matching-refs/...")."""
    return gh_call(method, "repos/" + REPOSITORY + path, payload)


def _run_git(repo, args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def _remote_tip(repo, remote, branch):
    out = _run_git(repo, ["ls-remote", remote, "refs/heads/" + branch])
    if out.returncode != 0:
        return None
    fields = out.stdout.split()
    return fields[0] if fields else ""


def claim_branch_lock(marker, document, head, branch, repo=ROOT, remote="origin"):
    """The one-shot lock, taken with the only GitHub write this cloud sandbox is allowed: a push to its own session branch.

    The sandbox proxy refuses POST /git/refs and any tag push (HTTP 403, measured 2026-12-07), so the tag lock cannot be
    created here. Instead: the marker file is created exclusively (O_CREAT|O_EXCL), committed ALONE on top of the
    authorized HEAD, and pushed with `--force-with-lease=refs/heads/<branch>:<head>`, which GitHub applies only if the
    branch tip is still exactly <head> -- one compare-and-swap, so of two runs from the same tip exactly one succeeds and
    the marker is durable on GitHub before any value is read. A run is refused unless it is on the authorized branch, the
    tracked tree is clean and the remote tip IS the authorized HEAD. If the push is refused the local commit and marker are
    undone and nothing is spent; if the outcome cannot be read back the lock is treated as possibly taken (never retried)."""
    marker = Path(marker)
    current = _run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    if current != branch:
        raise SystemExit(f"NOT_ON_THE_AUTHORIZED_EXECUTION_BRANCH_NOTHING_SPENT: {current} != {branch}")
    if _run_git(repo, ["rev-parse", "HEAD"]).stdout.strip() != head:
        raise SystemExit("LOCAL_HEAD_IS_NOT_THE_AUTHORIZED_HEAD_NOTHING_SPENT")
    if _run_git(repo, ["status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        raise SystemExit("TRACKED_TREE_NOT_CLEAN_NOTHING_SPENT")
    if _remote_tip(repo, remote, branch) != head:
        raise SystemExit("REMOTE_BRANCH_TIP_IS_NOT_THE_AUTHORIZED_HEAD_NOTHING_SPENT")
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise SystemExit("EXECUTION_MARKER_ALREADY_EXISTS: " + marker.name) from None
    with os.fdopen(fd, "w") as handle:
        handle.write(json.dumps({**document, "lock": "BRANCH_MARKER_COMPARE_AND_SWAP", "lockBranch": branch, "lockFromHead": head},
                                indent=1, default=str, sort_keys=True, ensure_ascii=False) + "\n")
    rel = str(marker.resolve().relative_to(Path(repo).resolve()))
    added = _run_git(repo, ["add", "--", rel])
    committed = added.returncode == 0 and _run_git(repo, ["commit", "-q", "-m", "execution lock: " + rel, "--", rel]).returncode == 0
    lock_commit = _run_git(repo, ["rev-parse", "HEAD"]).stdout.strip() if committed else head
    pushed = _run_git(repo, ["push", "--porcelain", f"--force-with-lease=refs/heads/{branch}:{head}", remote,
                             f"HEAD:refs/heads/{branch}"]) if committed and lock_commit != head else None
    tip = _remote_tip(repo, remote, branch)
    if committed and lock_commit != head and tip == lock_commit:
        return {"lock": "BRANCH_MARKER_COMPARE_AND_SWAP", "branch": branch, "fromHead": head, "lockCommit": lock_commit, "marker": rel}
    if tip is None:
        raise SystemExit("EXECUTION_LOCK_STATE_UNKNOWN_DO_NOT_RETRY: " + ((pushed.stderr if pushed else "") or "")[:200])
    if committed and lock_commit != head:
        _run_git(repo, ["reset", "-q", "--mixed", head])
    marker.unlink(missing_ok=True)
    raise SystemExit("EXECUTION_LOCK_NOT_TAKEN_NOTHING_SPENT: " + (((pushed.stdout + pushed.stderr) if pushed else "commit failed") or "")[-300:])


def lock_ref(market):
    return LOCK_PREFIX + "-" + market


def authorize(market, comment_id, git=_git, api=gh_api):
    """Steps 1-2. Returns (spec, authorization sha256, HEAD). Raises SystemExit before any value is read."""
    spec = load_spec()
    if not AUTH_PATH.exists():
        raise SystemExit("NO_OWNER_AUTHORIZATION: " + AUTH_PATH.name)
    raw = AUTH_PATH.read_bytes()
    auth = json.loads(raw)
    if auth.get("studyId") != R.STUDY or auth.get("protocolSha256") != spec["protocolSha256"]:
        raise SystemExit("AUTHORIZATION_DOES_NOT_PIN_THIS_PROTOCOL")
    for f in HARNESS_FILES:
        if auth.get("harnessSha256", {}).get(f) != sha_file(ROOT / f):
            raise SystemExit("AUTHORIZATION_DOES_NOT_PIN_THIS_HARNESS_FILE: " + f)
    if market not in auth.get("markets", []):
        raise SystemExit("MARKET_NOT_AUTHORIZED: " + market)
    if any(auth.get("acknowledgments", {}).get(k) is not True for k in ACKNOWLEDGMENTS):
        raise SystemExit("ACKNOWLEDGMENT_MISSING")
    if not isinstance(auth.get("executionBranch"), str) or not auth["executionBranch"]:
        raise SystemExit("AUTHORIZATION_NAMES_NO_EXECUTION_BRANCH")
    for rel, data in [(str(AUTH_PATH.relative_to(ROOT)), raw)] + [(f, (ROOT / f).read_bytes()) for f in HARNESS_FILES]:
        if git(["show", "HEAD:" + rel]) != data:
            raise SystemExit("NOT_COMMITTED_AT_HEAD: " + rel)
    for name in (f"{market}-result.json", f"{market}-execution-started.json", f"{market}-failure.json"):
        if (RESULT_DIR / name).exists():
            raise SystemExit("ALREADY_EXECUTED_FOR_THIS_MARKET: " + name)
    auth_sha = hashlib.sha256(raw).hexdigest()
    if not comment_id:
        raise SystemExit("OWNER_APPROVAL_COMMENT_REQUIRED")
    status, repo = api("GET", "")
    owner = (repo.get("owner") or {}).get("login") if status == 200 else None
    status, comment = api("GET", "/issues/comments/" + str(int(comment_id)))
    if status != 200 or not owner or (comment.get("user") or {}).get("login") != owner or comment.get("author_association") != "OWNER" \
            or auth.get("ownerLogin") != owner or auth_sha not in (comment.get("body") or ""):
        raise SystemExit("OWNER_APPROVAL_COMMENT_DOES_NOT_QUOTE_THIS_AUTHORIZATION")
    if comment.get("performed_via_github_app") is not None:
        # Claude and Codex post under the owner's account through their GitHub apps; such a comment could be written by the agent itself.
        raise SystemExit("APPROVAL_COMMENT_POSTED_THROUGH_AN_APP_NOT_BY_THE_OWNER")
    head = git(["rev-parse", "HEAD"]).decode().strip()
    status, refs = api("GET", "/git/matching-refs/" + lock_ref(market)[len("refs/"):])
    if status != 200 or not isinstance(refs, list):
        raise SystemExit("EXECUTION_LOCK_STATE_UNVERIFIABLE")
    if refs:
        raise SystemExit("EXECUTION_LOCK_ALREADY_EXISTS: " + market)
    status, _ = api("GET", "/git/commits/" + head)
    if status != 200:
        raise SystemExit("HEAD_IS_NOT_ON_GITHUB")
    return spec, auth_sha, head, auth["executionBranch"]


def _normalized(sid):
    return AN.obs_series(P.read_normalized((KR_SNAPSHOT / sid / "normalized.csv").read_bytes()))


def kr_inputs(spec):
    m = spec["markets"]["KR"]
    end = pd.Timestamp(m["windowEnd"])
    ref = _normalized("FDR_KS200")
    ref = ref[ref.index <= end]
    sessions = M.kr_sessions(str(ref.index.min().date()), str(end.date()))
    close = ref.reindex(sessions)
    spread = AN.derived_spread(_normalized("FRED_DGS10"), _normalized("FRED_DGS3MO"))
    states = K.layer_states(close, spread, _normalized("FRED_VIXCLS"), sessions, S.lag_days("FRED_DGS10"), S.lag_days("FRED_VIXCLS"))
    kodex = json.loads(KODEX_TR.read_text())
    tr = pd.Series({pd.Timestamp(q["date"]): float(q["Close"]) for q in kodex["correctedBenchmarkQuotes"]}).sort_index()
    tr = tr[tr.index <= end]
    schedule = K.decision_schedule(sessions, m["windowStart"], str(end.date()))
    schedule = schedule[schedule["executionDate"] > tr.index[0]].reset_index(drop=True)
    first = schedule["executionDate"].iloc[0]
    tr = tr.reindex(sessions[(sessions >= first) & (sessions <= end)])
    if tr.isna().any():
        raise SystemExit("KODEX_TR_MISSING_SESSION")
    rets = pd.DataFrame({"KODEX200": tr.pct_change()})
    # Distribution yield on the ex-date, D_t / P_{t-1} (official cash amount over the vendor's as-traded close), for the income-tax scenario only.
    traded = _normalized("YAHOO_069500")
    income = pd.DataFrame({"KODEX200": 0.0}, index=tr.index)
    for d in kodex["distributions"]:
        day = pd.Timestamp(d["exDate"])
        if day in income.index and income.index.get_loc(day) > 0:
            prev = income.index[income.index.get_loc(day) - 1]
            if prev not in traded.index:
                raise SystemExit("DISTRIBUTION_WITHOUT_PREVIOUS_TRADED_CLOSE: " + d["exDate"])
            income.loc[day, "KODEX200"] = float(d["cashKrwPerUnit"]) / float(traded[prev])
    bok = json.loads(BOK.read_text())
    rate = pd.Series({pd.Timestamp(e["date"]): float(e["annualRatePct"]) for e in bok["events"]}).sort_index()
    daily = rate.reindex(rate.index.union(sessions)).ffill().reindex(sessions)
    gap = pd.Series(np.r_[np.nan, (sessions[1:] - sessions[:-1]).days], index=sessions)
    cash = daily.shift(1) / 100.0 * gap / 365.0
    return {"states": states, "signal_close": close, "schedule": schedule, "returns": rets, "income": income, "cash_returns": cash,
            "ref_close": tr, "forward_worst": M.forward_targets(tr, K.FALSE_ALARM_HORIZON)["forwardWorstLoss"]}


def _get(url, attempts=4):
    """GET with a bounded backoff on 429 / 5xx; any other refusal is raised at once."""
    for k in range(attempts):
        req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or k == attempts - 1:
                raise
        time.sleep(5 * 2 ** k)
    raise RuntimeError("UNREACHABLE")


def probe_yahoo(ticker):
    """Pre-lock identity probe: the vendor's metadata for the last 5 sessions (after the analysis window). No in-window value is read."""
    meta = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=5d&interval=1d"))["chart"]["result"][0]["meta"]
    symbol = ticker.replace("%5E", "^").upper()
    if (meta.get("symbol") or "").upper() != symbol or meta.get("currency") != "USD":
        raise ValueError("IDENTITY_OR_CURRENCY_MISMATCH")
    return {"symbol": meta.get("symbol"), "currency": meta.get("currency"), "instrumentType": meta.get("instrumentType"),
            "firstTradeDate": meta.get("firstTradeDate")}


def preflight(spec, market, fetch_probe=probe_yahoo, fetch=None):
    """Step 3, before the lock. Returns {"required": ..., "optional": ...}; raises SystemExit when a REQUIRED source fails (nothing spent)."""
    pins = spec["markets"][market]["inputSha256"]
    out = {"inputs": {}, "required": {}, "optional": {}}
    for rel, digest in pins.items():
        if not (ROOT / rel).exists() or sha_file(ROOT / rel) != digest:
            raise SystemExit("PINNED_INPUT_CHANGED_NOTHING_SPENT: " + rel)
        out["inputs"][rel] = "SHA256_MATCH"
    if market == "KR":
        return out
    m = spec["markets"]["US"]
    for ticker in ("%5EGSPC", m["market"]):
        try:
            out["required"][ticker] = fetch_probe(ticker)
        except Exception as error:
            raise SystemExit(f"US_REQUIRED_SOURCE_BLOCKED_BEFORE_LOCK_NOTHING_SPENT: {ticker}: {str(error)[:120]}") from error
    try:
        (fetch or _get)("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3&cosd=2026-11-01")
        out["required"]["FRED_DTB3"] = "REACHABLE"
    except Exception as error:
        raise SystemExit("US_REQUIRED_SOURCE_BLOCKED_BEFORE_LOCK_NOTHING_SPENT: FRED_DTB3: " + str(error)[:120]) from error
    for ticker in list(m["defensive"]) + [m["satellite"]]:
        try:
            out["optional"][ticker] = {"status": "PROBED", **fetch_probe(ticker)}
        except Exception as error:   # an optional instrument never blocks another policy
            out["optional"][ticker] = {"status": "NOT_TESTED", "reason": "PRE_LOCK_PROBE_FAILED: " + str(error)[:120]}
    return out


def yahoo_total_return(ticker, start, end):
    """Native close plus cash distributions reinvested at the ex-date close ((P_t + D_t) / P_{t-1}); the vendor's adjusted close is never used, so
    no distribution is counted twice. A split, a non-USD quote or an identity mismatch refuses the instrument (NOT_TESTED), never repaired."""
    p1, p2 = int(pd.Timestamp(start).timestamp()), int((pd.Timestamp(end) + pd.Timedelta(days=1)).timestamp())
    raw = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1={p1}&period2={p2}&interval=1d&events=div%7Csplit")
    rows, dropped, identity = P.parse_yahoo_chart(raw, "close", True)
    if identity.get("symbol", "").upper() != ticker.replace("%5E", "^").upper() or identity.get("currency") != "USD":
        raise ValueError("IDENTITY_OR_CURRENCY_MISMATCH")
    result = json.loads(raw)["chart"]["result"][0]
    events = result.get("events") or {}
    if events.get("splits"):
        raise ValueError("SPLIT_PRESENT_NOT_RECONCILED")
    close = pd.Series({pd.Timestamp(d): v for d, v in rows}).sort_index()
    offset = int(result["meta"].get("gmtoffset", 0))
    div = pd.Series(0.0, index=close.index)
    for e in (events.get("dividends") or {}).values():
        day = pd.Timestamp(int(e["date"]) + offset, unit="s").normalize()
        if day not in div.index:
            raise ValueError("DIVIDEND_OFF_SESSION")
        div[day] += float(e["amount"])
    ret = (close + div) / close.shift(1) - 1.0
    income = div / close.shift(1)
    return ret, income.fillna(0.0), close, {"identity": identity, "dropped": dropped, "dividends": int((div > 0).sum())}


def fred_csv(series_id):
    raw = _get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}").decode()
    rows = list(csv.reader(io.StringIO(raw)))[1:]
    return pd.Series({pd.Timestamp(d): float(v) for d, v in rows if v not in (".", "")}).sort_index()


def us_inputs(spec, optional_ok):
    m = spec["markets"]["US"]
    start, end = m["windowStart"], m["windowEnd"]
    sessions = U.market_sessions("US", U.GRID_START, end)
    gspc = pd.Series({pd.Timestamp(d): v for d, v in P.parse_yahoo_chart(_get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?period1={int(pd.Timestamp(U.GRID_START).timestamp())}"
        f"&period2={int((pd.Timestamp(end) + pd.Timedelta(days=1)).timestamp())}&interval=1d"), "close", True)[0]}).sort_index()
    close = gspc.reindex(sessions)
    spread = AN.derived_spread(_normalized("FRED_DGS10"), _normalized("FRED_DGS3MO"))
    states = U.layer_states(close, spread, _normalized("FRED_VIXCLS"), sessions, "US")
    schedule = U.decision_schedule(sessions, start, end, "US")
    first = schedule["executionDate"].iloc[0]
    window = sessions[(sessions >= first) & (sessions <= pd.Timestamp(end))]
    returns, income, status = {}, {}, {}
    for asset in [m["market"]] + list(m["defensive"]) + [m["satellite"]]:
        if asset != m["market"] and asset not in optional_ok:
            status[asset] = {"status": "NOT_TESTED", "reason": "PRE_LOCK_PROBE_FAILED"}
            continue
        try:
            r, inc, _, meta = yahoo_total_return(asset, U.GRID_START, end)
            returns[asset], income[asset], status[asset] = r.reindex(window), inc.reindex(window).fillna(0.0), {"status": "ACQUIRED", **meta}
        except Exception as error:  # fail closed per instrument: NOT_TESTED, never filled
            status[asset] = {"status": "NOT_TESTED", "reason": str(error)[:200]}
    if status[m["market"]]["status"] != "ACQUIRED":
        raise SystemExit("MARKET_INSTRUMENT_NOT_ACQUIRED")
    cash = U.cash_interval_returns(fred_csv("DTB3"), window)
    ref = (1.0 + returns[m["market"]].fillna(0.0)).cumprod()
    return ({"states": states, "signal_close": close, "schedule": schedule, "returns": pd.DataFrame(returns), "income": pd.DataFrame(income),
             "cash_returns": cash, "ref_close": ref, "forward_worst": M.forward_targets(ref, K.FALSE_ALARM_HORIZON)["forwardWorstLoss"]}, status,
            close.reindex(window))


def us_reproduction_gate(states, close, schedule):
    """Before any new arm is read: C0 and C1 on the S&P 500 price index with zero cash and the sealed US costs must reproduce the sealed US C1
    primary reading (net annualized return and MDD, 1e-9). A mismatch stops interpretation: the inputs are then not the sealed inputs."""
    import base64
    import gzip
    sealed = json.loads(gzip.decompress(base64.b64decode((US_SEALED_RESULT / "result.json.gz.b64").read_bytes())))
    window = close[close.index >= schedule["executionDate"].iloc[0]]
    out, ok = {}, True
    for cid in ("C0", "C1"):
        t = K.candidate_targets(states, schedule, cid)["target"].tolist()
        s = K.path_summary(K.replay_path(window, schedule, t, buy_cost=U.US_BUY_COST, sell_cost=U.US_SELL_COST), K.replay_path(window, schedule, [1.0] * len(t)))
        ref = sealed["candidates"][cid]["net"]
        diff = max(abs(s["annualizedReturn"] - ref["annualizedReturn"]), abs(s["maxDrawdown"] - ref["maxDrawdown"]))
        out[cid] = {"maxAbsDifference": diff}
        ok &= diff <= 1e-9
    return {"status": "REPRODUCES_SEALED_US_C1" if ok else "REPRODUCTION_MISMATCH_NOT_INTERPRETED", "candidates": out}


def _write(path, document):
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=1, default=str, sort_keys=True, ensure_ascii=False) + "\n")
    return sha_file(path)


def execute(market, comment_id=None, git=_git, api=gh_api, probe=probe_yahoo, lock=claim_branch_lock):
    spec, auth_sha, head, branch = authorize(market, comment_id, git, api)
    checks = preflight(spec, market, probe)
    ref = lock(RESULT_DIR / f"{market}-execution-started.json",
               {"study": R.STUDY, "market": market, "protocolSha256": spec["protocolSha256"], "authorizationSha256": auth_sha,
                "approvalCommentId": comment_id, "head": head, "valuesReadBeforeThisMarker": 0, "preflight": checks,
                "startedAt": datetime.now(timezone.utc).isoformat()}, head, branch)
    try:
        config = {k: v for k, v in spec["markets"][market]["config"].items()}
        config["costs"] = {a: tuple(c) for a, c in config["costs"].items()}
        gate, status = None, {}
        if market == "KR":
            inputs = kr_inputs(spec)
        else:
            inputs, status, _ = us_inputs(spec, [t for t, v in checks["optional"].items() if v["status"] == "PROBED"])
            gate = us_reproduction_gate(inputs["states"], inputs["signal_close"], inputs["schedule"])
            if gate["status"] != "REPRODUCES_SEALED_US_C1":
                sha = _write(RESULT_DIR / "US-result.json", {"reproduction": gate, "instrumentStatus": status, "arms": None, "lockRef": ref})
                raise SystemExit("REPRODUCTION_MISMATCH_NOT_INTERPRETED (result written, sha256 " + sha + ")")
            config["defensive"] = [d for d in config["defensive"] if status.get(d, {}).get("status") == "ACQUIRED"]
            if status.get(config.get("satellite"), {}).get("status") != "ACQUIRED":
                config["satellite"] = None
        result = R.run_market(inputs, config)
        result.update({"instrumentStatus": status, "reproduction": gate, "protocolSha256": spec["protocolSha256"], "authorizationSha256": auth_sha,
                       "lockRef": ref, "head": head, "taxScenarioNature": spec["markets"][market]["taxScenarioNature"]})
        sha = _write(RESULT_DIR / f"{market}-result.json", result)
        report = RESULT_DIR / f"{market}-report-ko.md"
        report.write_text(R.report_markdown(json.loads(json.dumps(result, default=str)), spec.get("codexLink")))
        print(json.dumps({"market": market, "result": f"{market}-result.json", "sha256": sha, "report": report.name, "reportSha256": sha_file(report)}))
    except (Exception, SystemExit) as error:   # after the lock every failure is recorded and consumes this market (never the other)
        _write(RESULT_DIR / f"{market}-failure.json", {"market": market, "lockRef": ref, "consumed": True, "error": repr(error)[:500],
                                                       "traceback": traceback.format_exc()[-4000:]})
        raise SystemExit("FAILED_AFTER_LOCK_MARKET_CONSUMED: " + repr(error)[:200]) from error


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="validate", choices=("validate", "readiness", "execute"))
    parser.add_argument("--market", choices=("KR", "US"))
    parser.add_argument("--approval-comment", help="id of the repository owner's GitHub comment quoting the authorization file's sha256")
    args = parser.parse_args(argv)
    if args.command == "validate":
        validate()
    elif args.command == "readiness":
        readiness()
    else:
        if not args.market:
            raise SystemExit("--market required")
        execute(args.market, args.approval_comment)


if __name__ == "__main__":
    main()
