"""regime-policy-v1 runner.

  validate   (default) the committed spec equals the module protocol, and an invented market runs end to end. No real value is read.
  readiness  observation DATES and file presence only: which inputs exist, for which windows. No value is read.
  execute    --market KR|US. Refused unless docs/research-program/authorizations/regime-policy-v1.json exists, names an owner, pins this spec's
             protocolSha256 and the sha256 of every harness file, and authorizes that market. An exclusive marker is written BEFORE the first value
             is read, and a second execute for the same market is refused while the marker exists: one execution per market, no retry for a result.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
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
def authorize(market):
    spec = load_spec()
    if not AUTH_PATH.exists():
        raise SystemExit("NO_OWNER_AUTHORIZATION: " + AUTH_PATH.name)
    auth = json.loads(AUTH_PATH.read_text())
    if not auth.get("owner") or auth.get("protocolSha256") != spec["protocolSha256"]:
        raise SystemExit("AUTHORIZATION_DOES_NOT_PIN_THIS_PROTOCOL")
    for f in HARNESS_FILES:
        if auth.get("harnessSha256", {}).get(f) != sha_file(ROOT / f):
            raise SystemExit("AUTHORIZATION_DOES_NOT_PIN_THIS_HARNESS_FILE: " + f)
    if market not in auth.get("markets", []):
        raise SystemExit("MARKET_NOT_AUTHORIZED: " + market)
    marker = RESULT_DIR / f"{market}-EXECUTION-STARTED.json"
    if marker.exists():
        raise SystemExit("ALREADY_EXECUTED_FOR_THIS_MARKET: no retry for a result")
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"market": market, "protocolSha256": spec["protocolSha256"], "valuesReadBeforeThisMarker": 0,
                                  "startedAt": datetime.now(timezone.utc).isoformat()}, indent=1) + "\n")
    return spec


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


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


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


def us_inputs(spec):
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


def execute(market):
    spec = authorize(market)
    config = {k: v for k, v in spec["markets"][market]["config"].items()}
    config["costs"] = {a: tuple(c) for a, c in config["costs"].items()}
    if market == "KR":
        inputs, status = kr_inputs(spec), {}
    else:
        inputs, status, _ = us_inputs(spec)
        gate = us_reproduction_gate(inputs["states"], inputs["signal_close"], inputs["schedule"])
        if gate["status"] != "REPRODUCES_SEALED_US_C1":
            path = RESULT_DIR / "US-result.json"
            path.write_text(json.dumps({"reproduction": gate, "instrumentStatus": status, "arms": None}, indent=1, default=str) + "\n")
            raise SystemExit("REPRODUCTION_MISMATCH_NOT_INTERPRETED")
        config["defensive"] = [d for d in config["defensive"] if status.get(d, {}).get("status") == "ACQUIRED"]
        if status.get(config.get("satellite"), {}).get("status") != "ACQUIRED":
            config["satellite"] = None
    result = R.run_market(inputs, config)
    result["instrumentStatus"] = status
    if market == "US":
        result["reproduction"] = gate
    result["protocolSha256"] = spec["protocolSha256"]
    path = RESULT_DIR / f"{market}-result.json"
    path.write_text(json.dumps(result, indent=1, default=str, sort_keys=True) + "\n")
    print(json.dumps({"market": market, "result": str(path.relative_to(ROOT)), "sha256": sha_file(path)}))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="validate", choices=("validate", "readiness", "execute"))
    parser.add_argument("--market", choices=("KR", "US"))
    args = parser.parse_args(argv)
    if args.command == "validate":
        validate()
    elif args.command == "readiness":
        readiness()
    else:
        if not args.market:
            raise SystemExit("--market required")
        execute(args.market)


if __name__ == "__main__":
    main()
