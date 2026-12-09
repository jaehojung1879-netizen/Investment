"""technical-sar-v1 — outcome-free readiness and pre-outcome power. There is NO execute mode.

    python scripts/run_technical_sar_v1.py readiness   # writes docs/research-program/results/technical-sar-v1-readiness.json

Reads committed OHLC bytes only (SPY Yahoo chart 2026-11-10 snapshot, KOSPI 200 FDR snapshot), computes Parabolic SAR states, counts reversals,
prices the switching cost with the sealed regime-policy-v1 costs and simulates the minimum detectable effect on synthetic random walks. It computes
no forward return, no conditional return and no strategy NAV; the output passes `assert_outcome_free`.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import technical_sar_v1 as T  # noqa: E402

SPY = ROOT / "research" / "market_risk_discovery_v1" / "data" / "raw" / "yahoo-SPY-chart-20261110.json.gz"
KS200 = ROOT / "data" / "kr-market-risk-anatomy-v1" / "sources" / "FDR_KS200" / "raw_fdr.csv"
SPEC = ROOT / "docs" / "research-program" / "proposals" / "technical-sar-v1.json"
OUT = ROOT / "docs" / "research-program" / "results" / "technical-sar-v1-readiness.json"

# sealed regime-policy-v1 one-way costs (buy, sell); not re-estimated here
COSTS = {"SPY": (0.0008, 0.00083), "KODEX200": (0.0015, 0.0045)}
KS200_START = "1995-02-01"      # the FDR file lacks High/Low on 1995-01-04 and 1995-01-28; a missing bar is never bridged


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_spy():
    d = json.loads(gzip.decompress(SPY.read_bytes()))
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    idx = pd.to_datetime(r["timestamp"], unit="s").normalize()
    return pd.DataFrame({"Open": q["open"], "High": q["high"], "Low": q["low"], "Close": q["close"]}, index=idx).dropna(how="all")


def load_ks200():
    k = pd.read_csv(KS200, parse_dates=["Date"]).set_index("Date")
    return k.loc[k.index >= KS200_START, ["Open", "High", "Low", "Close"]]


def readiness():
    spy, ks = load_spy(), load_ks200()
    out = {"study": T.STUDY, "nature": "OUTCOME_FREE_READINESS_AND_PRE_OUTCOME_POWER",
           "inputs": {"SPY": {"path": str(SPY.relative_to(ROOT)), "sha256": sha(SPY)},
                      "KS200": {"path": str(KS200.relative_to(ROOT)), "sha256": sha(KS200), "windowStart": KS200_START}},
           "parameters": {"afStart": T.AF_START, "afStep": T.AF_STEP, "afMax": T.AF_MAX},
           "signals": {}, "switchingCost": {}, "power": {}}
    for name, frame in (("SPY", spy), ("KS200", ks)):
        for label, f in (("FULL", frame), ("SINCE_2013", frame[frame.index >= "2013-01-01"])):
            out["signals"][f"{name}_{label}"] = T.readiness(f)
    for asset, sig, cases in (("SPY", "SPY_FULL", {"SEALED": COSTS["SPY"]}),
                              ("KODEX200", "KS200_FULL", {"SEALED": COSTS["KODEX200"], "LOW_ASSUMPTION_3BP": (0.0003, 0.0003)})):
        rt = out["signals"][sig]["roundTripsPerYear"]
        w = out["signals"][sig]["longShareOfSessions"]
        for case, (b, s) in cases.items():
            drag = T.cost_drag(rt, b, s)
            gap = drag / (1.0 - w)
            out["switchingCost"][f"{asset}_{case}"] = {
                "roundTripsPerYear": rt, "oneWayCosts": [b, s], "annualDrag1x": round(drag, 5), "annualDrag2x": round(2 * drag, 5),
                # long/cash beats buy-and-hold before tax iff the market, in short-state sessions, earns at least `gap` per year less than cash
                "breakEvenCashMinusShortStateReturn": round(gap, 5),
                # implied long-minus-short state spread at break-even, under an ASSUMED unconditional equity premium over cash of 6%/yr
                "breakEvenStateSpreadAtAssumedPremium6pct": round((0.06 + gap) / w, 5),
            }
    out["power"]["timeSeries"] = {
        "US_SPY_FULL": T.null_power_time_series(len(spy), 0.18),
        "KR_KS200_FULL": T.null_power_time_series(len(ks), 0.24),
        "US_SINCE_2013": T.null_power_time_series(3480, 0.18),
        "KR_SINCE_2013": T.null_power_time_series(3380, 0.24),
    }
    out["power"]["crossSection"] = {
        "KR_TOP120_2013_2026": T.null_power_cross_section(120, 3380, 0.35, 0.55),
        "US_500_2013_2026": T.null_power_cross_section(500, 3480, 0.30, 0.50),
    }
    out["power"]["note"] = ("iid Gaussian random walks; real returns have volatility clustering and fat tails, so these MDEs are lower bounds. "
                            "Annualised units: time series = long-minus-short mean daily log return x 252; cross section = date-averaged "
                            "20-session long-minus-short excess log return x 252/20.")
    T.assert_outcome_free(out)
    return out


def main(argv):
    if len(argv) != 2 or argv[1] != "readiness":
        raise SystemExit("usage: run_technical_sar_v1.py readiness   (there is no execute mode)")
    if SPEC.exists():
        spec = json.loads(SPEC.read_text())
        if spec.get("historicalExecutionAuthorized") is not False:
            raise SystemExit("SPEC_MUST_STATE_NO_AUTHORIZATION")
    result = readiness()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"written": str(OUT.relative_to(ROOT)), "sha256": sha(OUT)}))


if __name__ == "__main__":
    main(sys.argv)
