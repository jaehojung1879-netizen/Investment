"""Integrated-policy backtest runner (prepared, NOT executed on real data).

Modes
  readiness   lists what exists on the signal-history ref and in committed result files; reads no price,
              return, NAV or outcome value (git ls-tree and committed status fields only).
  synthetic   runs the policy engine on an INVENTED monthly panel (labels SYN_*) to check mechanics:
              point-in-time weights, leg-only accounting block, costs, metrics, determinism.
  shadow      writes a prospective shadow snapshot (quant-only / integrated / AI-only) from a decisions.json;
              writes no ledger.
  execute     refuses unless an owner authorization file pins this protocol and code by SHA-256 AND the real
              data provider has been built for the return basis the owner chose (backtest-protocol-v1.json
              #dataEligibility.returnBasis). Neither exists in this change.

Reuse: K4 construction, KOSPI200 proxy and turnover are imported from research/kr_vmp_model_portfolio_v1/build.py
(#416); accounting classes from #424 apply_research_routes. Nothing here re-implements a producer.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROTOCOL_PATH = HERE / "backtest-protocol-v1.json"
AUTH_PATH = ROOT / "docs/research-program/authorizations/integrated-decision-backtest-v1.json"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


BUILD = _load("kr_vmp_build", "research/kr_vmp_model_portfolio_v1/build.py")
ROUTES = _load("apply_research_routes", "research/investment_opportunities_v1/apply_research_routes.py")
BLOCKED_CLASSES = ("BANK", "INSURANCE", "SECURITIES", "HOLDCO")
SPREAD_ONE_WAY = 0.0010  # assumption, stated as one (half-spread, KR large caps)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ policy engine (shared by every mode)
def block_invalid_legs(chars: pd.DataFrame, classes: dict) -> pd.DataFrame:
    """INTEGRATED-POLICY §3.3: an accounting-unsuitable leg is blocked; the company keeps its other legs."""
    out = chars.copy()
    cls = out.ticker.map(lambda t: classes.get(t, "NONFIN"))
    bad = cls.isin(BLOCKED_CLASSES)
    out.loc[bad, "ocf_me"] = np.nan
    out.loc[bad, "ope_be"] = np.nan
    return out


def target_weights(chars: pd.DataFrame, variant: str, classes: dict) -> dict:
    if variant == "BENCHMARK_KOSPI200_PROXY":
        return BUILD.kospi200_proxy(chars)
    if variant == "QUANT_ONLY_K4":
        return BUILD.jkp_k4(chars)[0]
    if variant == "INTEGRATED_K4_LEG_BLOCK":
        return BUILD.jkp_k4(block_invalid_legs(chars, classes))[0]
    raise ValueError(variant)


def trade_cost(prev: dict, cur: dict) -> float:
    names = set(prev) | set(cur)
    buys = sum(max(cur.get(t, 0) - prev.get(t, 0), 0) for t in names)
    sells = sum(max(prev.get(t, 0) - cur.get(t, 0), 0) for t in names)
    return (buys + sells) * (BUILD.COMMISSION + SPREAD_ONE_WAY) + sells * BUILD.SELL_TAX


def replay(provider, months: list, variant: str, classes: dict) -> dict:
    """Weights at month t use only provider.chars(t); return realised t -> t+1. Drift between rebalances."""
    nav, held, path, turns, costs, eff_n, wmax = 1.0, {}, [], [], [], [], []
    for t, t_next in zip(months[:-1], months[1:]):
        w = target_weights(provider.chars(t), variant, classes)
        c = trade_cost(held, w)
        turns.append(BUILD.turnover(held, w))
        costs.append(c)
        eff_n.append(1 / sum(x * x for x in w.values()))
        wmax.append(max(w.values()))
        r = provider.returns(t, t_next)
        gross = sum(wt * r.get(tk, 0.0) for tk, wt in w.items())
        nav *= (1 - c) * (1 + gross)
        path.append({"month": t_next, "nav": nav, "ret": (1 - c) * (1 + gross) - 1})
        held = {tk: wt * (1 + r.get(tk, 0.0)) / (1 + gross) for tk, wt in w.items()}
    return {"variant": variant, "path": path, "turnover": turns, "cost": costs, "effectiveN": eff_n, "maxWeight": wmax}


def metrics(run: dict, bench: dict | None = None, periods_per_year: int = 12) -> dict:
    r = np.array([p["ret"] for p in run["path"]])
    nav = np.cumprod(1 + r)
    yrs = len(r) / periods_per_year
    peak = np.maximum.accumulate(nav)
    down = r[r < 0]
    out = {"months": int(len(r)), "cagr": float(nav[-1] ** (1 / yrs) - 1), "mdd": float((nav / peak - 1).min()),
           "vol": float(r.std(ddof=1) * math.sqrt(periods_per_year)),
           "sharpeRf0": float(r.mean() / r.std(ddof=1) * math.sqrt(periods_per_year)),
           "sortinoRf0": float(r.mean() / down.std(ddof=1) * math.sqrt(periods_per_year)) if len(down) > 1 else None,
           "turnoverOneWayPerYear": float(np.sum(run["turnover"][1:]) / yrs),
           "costDragPerYear": float(np.sum(run["cost"]) / yrs),
           "effectiveNMean": float(np.mean(run["effectiveN"])), "maxWeightMean": float(np.mean(run["maxWeight"]))}
    if bench is not None:
        b = np.array([p["ret"] for p in bench["path"]])
        d = r - b
        out["excessCagr"] = out["cagr"] - float(np.prod(1 + b) ** (1 / yrs) - 1)
        roll = [np.prod(1 + r[i:i + 12]) - np.prod(1 + b[i:i + 12]) for i in range(len(r) - 11)]
        out["rolling12mWinRate"] = float(np.mean(np.array(roll) > 0)) if roll else None
        out["pairedMonthlyDiff"] = block_bootstrap_ci(d)
    return out


def block_bootstrap_ci(d: np.ndarray, block: int = 6, draws: int = 2000, seed: int = 20261209) -> dict:
    """Circular block bootstrap of the mean paired monthly difference (overlap-robust, fixed seed)."""
    rng = np.random.default_rng(seed)
    n = len(d)
    means = []
    for _ in range(draws):
        idx = np.concatenate([(np.arange(block) + s) % n for s in rng.integers(0, n, math.ceil(n / block))])[:n]
        means.append(d[idx].mean())
    lo, hi = np.percentile(means, [2.5, 97.5])
    return {"mean": float(d.mean()), "ci95": [float(lo), float(hi)], "block": block, "draws": draws}


# ------------------------------------------------------------------ synthetic mode
class SyntheticProvider:
    """Invented panel. Legs carry a small planted premium so the mechanics can be seen; labels SYN_*."""

    def __init__(self, n_names=60, n_months=48, seed=7):
        rng = np.random.default_rng(seed)
        self.months = [f"SYN_M{m:03d}" for m in range(n_months)]
        self.tickers = [f"SYN_{i:03d}" for i in range(n_names)]
        self.classes = {t: ("BANK" if i % 10 == 0 else "HOLDCO" if i % 10 == 1 else "NONFIN") for i, t in enumerate(self.tickers)}
        base = rng.lognormal(np.log(3e12), 1.0, n_names)
        self._chars, self._rets = {}, {}
        for m, month in enumerate(self.months):
            ocf, ope, mom = rng.normal(0.1, 0.05, n_names), rng.normal(0.12, 0.06, n_names), rng.normal(0.1, 0.3, n_names)
            self._chars[month] = pd.DataFrame({"ticker": self.tickers, "name": self.tickers, "common": True,
                                               "marketCap": base * np.exp(rng.normal(0, 0.05, n_names)),
                                               "ocf_me": ocf, "ope_be": ope, "ret_12_1": mom})
            z = (ocf - 0.1) / 0.05 + (ope - 0.12) / 0.06 + (mom - 0.1) / 0.3
            self._rets[month] = dict(zip(self.tickers, rng.normal(0.008, 0.07, n_names) + 0.002 * z))

    def chars(self, month):
        return self._chars[month]

    def returns(self, month, month_next):
        return self._rets[month]


def synthetic() -> dict:
    p = SyntheticProvider()
    runs = {v: replay(p, p.months, v, p.classes) for v in
            ("BENCHMARK_KOSPI200_PROXY", "QUANT_ONLY_K4", "INTEGRATED_K4_LEG_BLOCK")}
    bench = runs["BENCHMARK_KOSPI200_PROXY"]
    return {"evidenceClass": "SYNTHETIC_MECHANICS_CHECK_NOT_EVIDENCE",
            "metrics": {v: metrics(r, None if v.startswith("BENCH") else bench) for v, r in runs.items()},
            "ablationAccountingLegBlock": metrics(runs["INTEGRATED_K4_LEG_BLOCK"], runs["QUANT_ONLY_K4"])["pairedMonthlyDiff"]}


# ------------------------------------------------------------------ readiness (no values read)
def _ls(ref: str, path: str) -> list:
    res = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "-r", "--name-only", ref, path],
                         capture_output=True, text=True, check=False)
    return [x for x in res.stdout.splitlines() if x]


def _years(files: list) -> list:
    ys = sorted({int(s) for f in files for s in __import__("re").findall(r"(20\d\d)", Path(f).name)})
    return [ys[0], ys[-1]] if ys else []


READINESS_CHECKS = {
    "kr_universe_monthly": lambda ref: {"files": len(f := _ls(ref, "ledger/universe/kr")), "years": _years(f)},
    "kr_prices": lambda ref: {"files": len(f := _ls(ref, "ledger/prices/kr")), "years": _years(f),
                              "basis": "KRX as-traded bars, no distributions (price return only)"},
    "kr_fundamentals": lambda ref: {"files": len(f := _ls(ref, "ledger/fundamentals/kr-candidate-merged")), "years": _years(f)},
    "replay_v16_ledger": lambda ref: {"files": len(_ls(ref, "ledger/historical/replay-v16")),
                                      "basis": "as-traded close with forward-accumulated partial distributions"},
    "kr_terminal_consideration": lambda ref: {"status": json.loads((ROOT / "docs/results/kr-terminal-action-reconstruction-v2.json").read_text()).get("foundationStatus"),
                                              "rule": "a path holding an unresolved terminated name is BLOCKED, never zero-filled"},
    "us_price_ledger": lambda ref: {"files": len(_ls(ref, "ledger/prices/us")), "note": "no US daily price ledger on signal-history"},
}


def readiness(ref: str) -> dict:
    checks = {k: fn(ref) for k, fn in READINESS_CHECKS.items()}
    proto = json.loads(PROTOCOL_PATH.read_text())
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", ref], capture_output=True, text=True).stdout.strip()
    return {"ref": ref, "refCommit": commit, "readValues": "NONE (file listings and committed status fields only)", "checks": checks,
            "cells": proto["cells"], "blockers": proto["dataEligibility"]["blockers"]}


# ------------------------------------------------------------------ shadow snapshot (prospective, no ledger)
def shadow(decisions_path: Path) -> dict:
    d = json.loads(decisions_path.read_text())
    integ = [r["ticker"] for r in d["rows"] if r["directBook"]["level"] in (1, 2)]
    quant = sorted([r["ticker"] for r in d["rows"] if r["groupBook"]["member"]])
    return {"schema": "shadow-snapshot-v1", "asOf": d["asOf"], "decisionsSha256": sha256(decisions_path),
            "paths": {"QUANT_ONLY": {"members": quant, "note": "group books as produced (K4 KR; SPMO replica US)"},
                      "INTEGRATED": {"directLevel1And2": sorted(integ), "groupBooks": "same as QUANT_ONLY"},
                      "AI_ONLY": {"status": "NOT_GENERATED",
                                  "requirement": "isolated session, same information budget, no repository research access; see BACKTEST-PREREG-ko.md §6"}},
            "ledgerWrite": "NONE (automatic recording needs separate owner approval)"}


# ------------------------------------------------------------------ execute (gated)
def execute() -> None:
    if not AUTH_PATH.exists():
        raise SystemExit("REFUSED: no owner authorization file " + str(AUTH_PATH.relative_to(ROOT)))
    auth = json.loads(AUTH_PATH.read_text())
    if auth.get("protocolSha256") != sha256(PROTOCOL_PATH) or auth.get("runnerSha256") != sha256(Path(__file__)):
        raise SystemExit("REFUSED: authorization does not pin this protocol and runner")
    raise SystemExit("REFUSED: REAL_PROVIDER_NOT_BUILT (return basis decision pending; BACKTEST-PREREG-ko.md §4)")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["readiness", "synthetic", "shadow", "execute"])
    ap.add_argument("--ref", default="origin/signal-history")
    ap.add_argument("--decisions", default=str(HERE / "out-20261209/decisions.json"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.mode == "execute":
        execute()
        return
    out = {"readiness": lambda: readiness(a.ref), "synthetic": synthetic,
           "shadow": lambda: shadow(Path(a.decisions))}[a.mode]()
    text = json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if a.out:
        Path(a.out).write_text(text)
    else:
        print(text)


if __name__ == "__main__":
    main()
