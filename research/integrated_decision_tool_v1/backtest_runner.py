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
# Attempt 1 (authorization integrated-decision-backtest-v1.json, lock .lock, result out-20261210/backtest-result-v1.json)
# was consumed on 2026-12-10: every path stopped on a delisted name re-selected after its last trade, before any
# return was computed. Attempt 2 needs its own owner authorization and lock; attempt 1's files are kept unchanged.
AUTH_PATH = ROOT / "docs/research-program/authorizations/integrated-decision-backtest-v1-attempt2.json"
LOCK_PATH = ROOT / "docs/research-program/authorizations/integrated-decision-backtest-v1-attempt2.lock"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


BUILD = _load("kr_vmp_build", "research/kr_vmp_model_portfolio_v1/build.py")
from pipeline import benchmark_alpha as BA  # noqa: E402  (path set by build.py)
from pipeline import portfolio_validation as PV  # noqa: E402
ROUTES = _load("apply_research_routes", "research/investment_opportunities_v1/apply_research_routes.py")
BLOCKED_CLASSES = ("BANK", "INSURANCE", "SECURITIES", "HOLDCO")
DEPENDENCIES = (ROOT / "research/kr_vmp_model_portfolio_v1/build.py",
                ROOT / "research/investment_opportunities_v1/apply_research_routes.py",
                ROOT / "pipeline/benchmark_alpha.py", ROOT / "pipeline/portfolio_validation.py",
                HERE / "bt-inputs/nyse-me-breakpoints.json", HERE / "bt-inputs/usdkrw-dexkous.json")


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


CORE_WEIGHT_E = 0.70  # policy-v1 allocation: core 70% / strategy sleeve 30% (KR); the direct AI layer has no PIT history


def target_weights(chars: pd.DataFrame, variant: str, classes: dict) -> dict:
    if variant == "BENCHMARK_KOSPI200_PROXY":
        return BUILD.kospi200_proxy(chars)
    if variant == "QUANT_ONLY_K4":
        return BUILD.jkp_k4(chars)[0]
    if variant == "INTEGRATED_K4_LEG_BLOCK":
        return BUILD.jkp_k4(block_invalid_legs(chars, classes))[0]
    if variant == "INTEGRATED_POLICY_MACHINE_READABLE":
        # policy-v1 allocation replayed with what is machine-readable at each date: market core (KOSPI200 proxy) +
        # leg-blocked K4 sleeve. The direct AI layer is ABSENT (no point-in-time analysis exists), never proxied.
        core, sleeve = BUILD.kospi200_proxy(chars), BUILD.jkp_k4(block_invalid_legs(chars, classes))[0]
        out = {t: CORE_WEIGHT_E * w for t, w in core.items()}
        for t, w in sleeve.items():
            out[t] = out.get(t, 0.0) + (1 - CORE_WEIGHT_E) * w
        return out
    raise ValueError(variant)


def dated_rates(as_of: str | None) -> tuple[float, float]:
    """(one-way cost, sell tax) from the repository's dated KR schedule; synthetic months use the 2026 rate."""
    date = as_of if as_of and as_of[:2] == "20" else "2026-12-01"
    pol = PV._dated_cost_policy(dict(BA.REALISTIC_COSTS["KR"]), date)
    return (pol["commissionBps"] + pol["spreadBps"] / 2) / 1e4, pol["sellTaxBps"] / 1e4


def trade_cost(prev: dict, cur: dict, as_of: str | None = None) -> float:
    """Cost as a fraction of pre-trade NAV. prev are drifted weights summing to 1 (or {} at the first build)."""
    one_way, tax = dated_rates(as_of)
    names = set(prev) | set(cur)
    buys = sum(max(cur.get(t, 0) - prev.get(t, 0), 0) for t in names)
    sells = sum(max(prev.get(t, 0) - cur.get(t, 0), 0) for t in names)
    return (buys + sells) * one_way + sells * tax


class MissingReturn(Exception):
    pass



def exec_status(provider, ticker: str, month: str) -> str:
    """R5 (pre-outcome, after attempt 1 blocked on it): what can be done with `ticker` at the execution close after
    `month`. TRADES: it has a bar that day. HALTED: no bar that day but it trades again later (cannot be bought or
    sold; a held position stays frozen at its drifted weight). TERMINATED: it never trades on or after that day; under
    the R4 bounds its value was already settled in the period that contained its last trade, so the position is cash.
    A provider without dated bars (synthetic) treats every name as TRADES."""
    status = getattr(provider, "exec_status", None)
    return status(ticker, month) if status else "TRADES"


def executable_weights(provider, month: str, target: dict, held: dict) -> dict:
    """R5: the target can only be traded where the name trades on the execution date. Untradable target names are
    dropped and the tradable ones scaled to the capital not frozen in halted holdings; halted holdings keep their
    drifted weight. The signal is unchanged; only what can be executed is."""
    frozen = {t: wt for t, wt in held.items() if wt > 0 and exec_status(provider, t, month) == "HALTED"}
    keep = {t: wt for t, wt in target.items() if wt > 0 and t not in frozen
            and exec_status(provider, t, month) == "TRADES"}
    total = sum(keep.values())
    room = max(1.0 - sum(frozen.values()), 0.0)
    out = {t: wt * room / total for t, wt in keep.items()} if total > 0 else {}
    out.update(frozen)
    return out

def replay(provider, months: list, variant: str, classes: dict) -> dict:
    """Weights at month t use only provider.chars(t); return realised t -> t+1; weights drift between rebalances.

    A held name without a realised return is NEVER treated as 0%: the path stops there and is reported BLOCKED
    with the first failure (month, names), the rule of the KR terminal-consideration foundation."""
    nav, held, path, turns, costs, eff_n, wmax = 1.0, {}, [], [], [], [], []
    for t, t_next in zip(months[:-1], months[1:]):
        held = {tk: wt for tk, wt in held.items() if exec_status(provider, tk, t) != "TERMINATED"}
        w = executable_weights(provider, t, target_weights(provider.chars(t), variant, classes), held)
        c = trade_cost(held, w, t)
        r = provider.returns(t, t_next, names=set(w))
        missing = sorted(tk for tk, wt in w.items() if wt > 0 and (tk not in r or r[tk] is None))
        if missing:
            return {"variant": variant, "blocked": True, "firstFailure": {"month": t, "next": t_next, "names": missing},
                    "path": path, "turnover": turns, "cost": costs, "effectiveN": eff_n, "maxWeight": wmax}
        turns.append(BUILD.turnover(held, w))
        costs.append(c)
        eff_n.append(1 / sum(x * x for x in w.values()))
        wmax.append(max(w.values()))
        gross = sum(wt * r[tk] for tk, wt in w.items())
        nav *= (1 - c) * (1 + gross)
        path.append({"month": t_next, "nav": nav, "ret": (1 - c) * (1 + gross) - 1, "grossRet": gross, "cost": c})
        held = {tk: wt * (1 + r[tk]) / (1 + gross) for tk, wt in w.items()}
    return {"variant": variant, "blocked": False, "path": path, "turnover": turns, "cost": costs, "effectiveN": eff_n,
            "maxWeight": wmax}


def metrics(run: dict, bench: dict | None = None, periods_per_year: int = 12, rf_per_period: float = 0.0) -> dict:
    """MDD includes the initial capital (NAV 1.0 before the first period); Sortino uses the downside deviation
    sqrt(mean(min(r - rf, 0)^2)) over ALL periods, not the standard deviation of the negative periods."""
    if run.get("blocked"):
        return {"blocked": True, "firstFailure": run["firstFailure"], "monthsBeforeBlock": len(run["path"])}
    r = np.array([p["ret"] for p in run["path"]])
    g = np.array([p.get("grossRet", p["ret"]) for p in run["path"]])
    nav = np.concatenate([[1.0], np.cumprod(1 + r)])
    yrs = len(r) / periods_per_year
    peak = np.maximum.accumulate(nav)
    ex = r - rf_per_period
    dd = math.sqrt(float(np.mean(np.minimum(ex, 0.0) ** 2)))
    out = {"months": int(len(r)), "cagr": float(nav[-1] ** (1 / yrs) - 1),
           "cagrBeforeCost": float(np.prod(1 + g) ** (1 / yrs) - 1), "mdd": float((nav / peak - 1).min()),
           "vol": float(r.std(ddof=1) * math.sqrt(periods_per_year)),
           "sharpe": float(ex.mean() / r.std(ddof=1) * math.sqrt(periods_per_year)),
           "sortino": float(ex.mean() / dd * math.sqrt(periods_per_year)) if dd > 0 else None,
           "rfPerPeriod": rf_per_period,
           "turnoverOneWayPerYear": float(np.sum(run["turnover"][1:]) / yrs),
           "costDragPerYear": float(np.sum(run["cost"]) / yrs),
           "effectiveNMean": float(np.mean(run["effectiveN"])), "maxWeightMean": float(np.mean(run["maxWeight"]))}
    if bench is not None:
        if bench.get("blocked"):
            return {**out, "benchmarkBlocked": bench["firstFailure"]}
        b = np.array([p["ret"] for p in bench["path"]])
        d = r - b
        out["rollingWinRate"] = {str(h): (float(np.mean([np.prod(1 + r[i:i + h]) > np.prod(1 + b[i:i + h])
                                                         for i in range(len(r) - h + 1)])) if len(r) >= h else None)
                                 for h in (6, 12, 24, 36, 60)}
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

    def returns(self, month, month_next, names=None):
        return self._rets[month]


def synthetic() -> dict:
    p = SyntheticProvider()
    runs = {v: replay(p, p.months, v, p.classes) for v in
            ("BENCHMARK_KOSPI200_PROXY", "QUANT_ONLY_K4", "INTEGRATED_K4_LEG_BLOCK", "INTEGRATED_POLICY_MACHINE_READABLE")}
    bench = runs["BENCHMARK_KOSPI200_PROXY"]
    return {"evidenceClass": "SYNTHETIC_MECHANICS_CHECK_NOT_EVIDENCE",
            "metrics": {v: metrics(r, None if v.startswith("BENCH") else bench) for v, r in runs.items()},
            "ablationAccountingLegBlock": metrics(runs["INTEGRATED_K4_LEG_BLOCK"], runs["QUANT_ONLY_K4"])["pairedMonthlyDiff"]}


# ------------------------------------------------------------------ real KR provider (signal-history)
class RealKRProvider:
    """Point-in-time KR panel from the signal-history ledger.

    Universe: monthly KRX top-300 snapshots (ledger/universe/kr). Characteristics: #416 build.characteristics at
    each snapshot (DART filings visible on that date, 12-1 momentum from KRX bars). NYSE breakpoints and USDKRW are
    the values of the month before / the day of each snapshot (bt-inputs/, current vintage of both series), not the
    2026 constants build.py uses for its single current date. Returns: split-adjusted KRX as-traded closes between
    consecutive snapshots -- PRICE RETURN ONLY (return basis A). A held name is marked at its last traded close on or
    before each date (a suspension carries the last trade, as KRX itself does); a name that never trades again
    has no return and blocks a path that holds it."""

    TERMINAL_RULES = ("BLOCK", "LAST_TRADE", "ZERO")

    def __init__(self, ref: str = "origin/signal-history", start: str = "2016-01-01", tmp: Path | None = None,
                 terminal: str = "BLOCK"):
        import gzip
        if terminal not in self.TERMINAL_RULES:
            raise ValueError(terminal)
        self.terminal = terminal
        self.terminalEvents = []
        from collections import defaultdict
        self.ref = ref
        self.commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", ref], capture_output=True, text=True,
                                     check=True).stdout.strip()
        files = (_ls(ref, "ledger/prices/kr") + _ls(ref, "ledger/universe/kr")
                 + _ls(ref, "ledger/fundamentals/kr-candidate-merged"))
        files = [f for f in files if f.endswith(".jsonl.gz")]
        self.inputs = {}
        prices, universe, filings = defaultdict(list), defaultdict(list), defaultdict(list)
        for f in files:
            blob = subprocess.run(["git", "-C", str(ROOT), "show", f"{self.commit}:{f}"], capture_output=True,
                                  check=True).stdout
            self.inputs[f] = hashlib.sha256(blob).hexdigest()
            for line in gzip.decompress(blob).decode("utf-8").splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                if "/prices/" in f:
                    prices[r["ticker"]].append(r)
                elif "/universe/" in f:
                    universe[r["date"]].append(r)
                else:
                    filings[r["ticker"]].append(r)
        self.frames = {t: BUILD.KP.frame_from_rows(rows) for t, rows in prices.items()}
        self.universe, self.filings = universe, filings
        self.calendar = pd.DatetimeIndex(sorted({d for f in self.frames.values() for d in f.index}))
        self.months = sorted(d for d in universe if d >= start)
        self.bp = json.loads((HERE / "bt-inputs/nyse-me-breakpoints.json").read_text())["months"]
        self.fx = json.loads((HERE / "bt-inputs/usdkrw-dexkous.json").read_text())["daily"]
        self.classes = {}
        self._chars = {}

    def pit_constants(self, date: str) -> dict:
        prev_month = (pd.Timestamp(date) - pd.DateOffset(months=1)).strftime("%Y-%m")
        bp = self.bp.get(prev_month)
        fx_days = [d for d in self.fx if d <= date]
        if not bp or not fx_days:
            raise KeyError(f"no PIT breakpoint/FX for {date}")
        return {"p20": bp["p20"], "p80": bp["p80"], "breakpointMonth": prev_month, "usdkrw": self.fx[max(fx_days)],
                "fxDate": max(fx_days)}

    def chars(self, month: str) -> pd.DataFrame:
        if month not in self._chars:
            c = self.pit_constants(month)
            BUILD.NYSE_P20_USD_M, BUILD.NYSE_P80_USD_M, BUILD.USDKRW = c["p20"], c["p80"], c["usdkrw"]
            frame, _ = BUILD.characteristics(month, self.universe, self.frames, self.filings, self.calendar)
            self._chars[month] = frame
        else:  # constants must match the month whose weights are being built
            c = self.pit_constants(month)
            BUILD.NYSE_P20_USD_M, BUILD.NYSE_P80_USD_M, BUILD.USDKRW = c["p20"], c["p80"], c["usdkrw"]
        return self._chars[month]

    def mark_date(self, ticker: str, date: str):
        """Last traded session on or before `date`: a halted name is carried at its last trade, as KRX itself does
        (the panel drops zero-volume rows). Only prices on or before `date` value the position. A name that never
        trades again after `date` (termination, or halted at the end of the ledger) returns None and blocks the path:
        its terminal consideration is unresolved, so no value is invented for it."""
        f = self.frames.get(ticker)
        if f is None or f.empty:
            return None
        d = pd.Timestamp(date)
        idx = f.index[f.index <= d]
        if idx.empty or (idx[-1] < d and f.index[-1] <= d):
            return None
        return idx[-1]

    def has_bar(self, ticker: str, date: str) -> bool:
        return self.mark_date(ticker, date) is not None

    def exec_date(self, signal_date: str) -> str:
        """R3: a book built from the snapshot of `signal_date` (its closes, volumes and universe) trades at the NEXT
        exchange session's close, never at the close it was computed from."""
        later = self.calendar[self.calendar > pd.Timestamp(signal_date)]
        return later[0].strftime("%Y-%m-%d") if len(later) else signal_date

    def exec_status(self, ticker: str, month: str) -> str:
        f = self.frames.get(ticker)
        e0 = pd.Timestamp(self.exec_date(month))
        if f is None or f.empty or f.index[-1] < e0:
            return "TERMINATED"
        return "TRADES" if e0 in f.index else "HALTED"

    def returns(self, month: str, month_next: str, names=None) -> dict:
        """Holding-period return from the execution close after `month` to the execution close after `month_next`.
        A name that never trades again inside the period follows the pre-declared terminal rule (R4): BLOCK (primary,
        None), LAST_TRADE (upper bound: exits at its last traded close) or ZERO (lower bound: total loss)."""
        out = {}
        e0, e1 = self.exec_date(month), self.exec_date(month_next)
        for t in {r["ticker"] for r in self.universe[month]} | set(names or ()):
            a, b = self.mark_date(t, e0), self.mark_date(t, e1)
            if a is None:
                out[t] = None
            elif b is not None:
                out[t] = 0.0 if a == b else BUILD.split_adjusted_return(self.frames[t], a, b)
            elif self.terminal == "BLOCK":
                out[t] = None
            else:
                last = self.frames[t].index[-1]
                out[t] = (-1.0 if self.terminal == "ZERO" else
                          0.0 if a == last else BUILD.split_adjusted_return(self.frames[t], a, last))
                self.terminalEvents.append({"ticker": t, "period": [e0, e1], "lastTrade": last.strftime("%Y-%m-%d")})
        return out

    def stale_marks(self, names, date: str) -> int:
        d = pd.Timestamp(date)
        return sum(1 for t in names if (m := self.mark_date(t, date)) is not None and m != d)


VARIANTS = ("BENCHMARK_KOSPI200_PROXY", "QUANT_ONLY_K4", "INTEGRATED_K4_LEG_BLOCK", "INTEGRATED_POLICY_MACHINE_READABLE")


def dryrun(ref: str, start: str) -> dict:
    """Builds every month's weights on real data and checks that each held name has a bar on the next snapshot
    date (presence only). Reads NO return, NAV or performance value."""
    p = RealKRProvider(ref, start)
    classes = ROUTES.KR_ACCOUNTING_CLASS  # today's explicit FINANCIALS map (a name financial only in the past is missed)
    out = {"evidenceClass": "OUTCOME_FREE_DRY_RUN", "refCommit": p.commit, "inputs": len(p.inputs),
           "months": [p.months[0], p.months[-1], len(p.months)], "returnBasis": "A: price return (KRX bars, no distributions)",
           "readValues": "characteristics and weights only; next-session bar PRESENCE, no return",
           "executionTiming": "R3 next session close after each snapshot", "variants": {}}
    for v in VARIANTS:
        first_block, names_per_month, fails, stale, terminal = None, [], [], 0, 0
        for t, t_next in zip(p.months[:-1], p.months[1:]):
            try:
                w = target_weights(p.chars(t), v, classes)
            except Exception as e:  # noqa: BLE001 - a month the construction cannot build is reported
                fails.append({"month": t, "error": f"{type(e).__name__}: {e}"[:160]})
                continue
            names_per_month.append(len(w))
            e0, e1 = p.exec_date(t), p.exec_date(t_next)
            missing = sorted(tk for tk in w if not (p.has_bar(tk, e0) and p.has_bar(tk, e1)))
            terminal += len(missing)
            stale += p.stale_marks([tk for tk in w if tk not in missing], e1)
            if missing and first_block is None:
                first_block = {"month": t, "next": t_next, "names": missing[:10], "count": len(missing)}
        out["variants"][v] = {"monthsBuilt": len(names_per_month), "constructionFailures": fails[:5],
                              "constructionFailureCount": len(fails),
                              "namesPerMonth": [min(names_per_month), int(np.median(names_per_month)), max(names_per_month)]
                              if names_per_month else None,
                              "firstMonthWithAnUnpricedHolding": first_block,
                              "heldNameMonthsMarkedAtAnEarlierTrade": stale,
                              "heldNamePeriodsWithoutALaterTrade": terminal}
    out["pathCompletionR5"] = path_completion(p, classes)
    out["pitConstants"] = {m: p.pit_constants(m) for m in (p.months[0], p.months[-2])}  # last month is only a t+1 mark
    return out


def path_completion(p, classes) -> dict:
    """Presence-only replay of the execute loop (R5 executable weights, terminated holdings to cash, frozen halted
    holdings) for each terminal rule: where would a path stop? Reads bar DATES only, never a price or a return.
    Holdings are carried at target weights (no drift), which is enough to know WHICH names are held."""
    out = {}
    start = first_constructible(p, classes)
    for rule in RealKRProvider.TERMINAL_RULES:
        res = {}
        for v in VARIANTS:
            held, block, frozen_months, dropped = {}, None, 0, 0
            for t, t_next in zip(p.months[start:-1], p.months[start + 1:]):
                held = {tk: wt for tk, wt in held.items() if exec_status(p, tk, t) != "TERMINATED"}
                target = target_weights(p.chars(t), v, classes)
                w = executable_weights(p, t, target, held)
                dropped += sum(1 for tk in target if tk not in w)
                frozen_months += sum(1 for tk in w if exec_status(p, tk, t) == "HALTED")
                e0, e1 = p.exec_date(t), p.exec_date(t_next)
                bad = sorted(tk for tk in w if p.mark_date(tk, e0) is None
                             or (p.mark_date(tk, e1) is None and rule == "BLOCK"))
                if bad:
                    block = {"month": t, "next": t_next, "names": bad[:10]}
                    break
                held = w
            res[v] = {"completes": block is None, "firstBlock": block, "targetNamesNotExecutable": dropped,
                      "frozenHaltedHoldingMonths": frozen_months}
        out[rule] = res
    return out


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
def _slice(run: dict, months: int) -> dict:
    """The last `months` periods of a completed run, for the recent-window reading (same path, not a new run)."""
    k = len(run["path"]) - months
    if k <= 0:
        return run
    return {**run, "path": run["path"][k:], "turnover": run["turnover"][k:], "cost": run["cost"][k:],
            "effectiveN": run["effectiveN"][k:], "maxWeight": run["maxWeight"][k:]}


def yearly(run: dict) -> dict:
    if run.get("blocked"):
        return {}
    out = {}
    for pt in run["path"]:
        y = pt["month"][:4]
        out[y] = out.get(y, 1.0) * (1 + pt["ret"])
    return {y: round(v - 1, 6) for y, v in out.items()}


def first_constructible(p, classes) -> int:
    """Index of the first month at which every variant builds a book (K4 needs visible filings; DART starts 2015)."""
    for i, m in enumerate(p.months[:-1]):
        try:
            for v in VARIANTS:
                if not target_weights(p.chars(m), v, classes):
                    raise ValueError("empty book")
        except (IndexError, ValueError, KeyError):
            continue
        return i
    raise SystemExit("no month where every variant builds")


def check_authorization(ref_commit: str, start: str, out_path: Path | None) -> dict:
    """The owner file binds everything one run depends on; any mismatch refuses before a value is read."""
    if not AUTH_PATH.exists():
        raise SystemExit("REFUSED: no owner authorization file " + str(AUTH_PATH.relative_to(ROOT)))
    auth = json.loads(AUTH_PATH.read_text())
    need = {"protocolSha256": sha256(PROTOCOL_PATH), "runnerSha256": sha256(Path(__file__)),
            "dependencySha256": {str(Path(f).relative_to(ROOT)): sha256(Path(f)) for f in DEPENDENCIES},
            "refCommit": ref_commit, "start": start, "returnBasis": "A_PRICE_BOTH_SIDES"}
    for k, v in need.items():
        if auth.get(k) != v:
            raise SystemExit(f"REFUSED: authorization field {k} does not match this run")
    if out_path is None or out_path.exists() or LOCK_PATH.exists():
        raise SystemExit("REFUSED: one-shot -- an output path that does not exist yet is required and no lock may exist")
    return auth


def execute(ref: str, start: str, out_path: Path | None) -> dict:
    """One authorised run of the frozen protocol: primary (BLOCK) plus the two pre-declared terminal bounds."""
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", ref], capture_output=True, text=True,
                            check=True).stdout.strip()
    auth = check_authorization(commit, start, out_path)
    LOCK_PATH.write_text(json.dumps({"refCommit": commit, "start": start, "out": str(out_path)}) + "\n")
    classes = ROUTES.KR_ACCOUNTING_CLASS
    res = {"evidenceClass": "EXPLORATORY_DEVELOPMENT_ON_OUTCOME_EXPOSED_KR_HISTORY",
           "returnBasis": "A: price return on both sides (no distributions) - diagnostic, not economic performance",
           "refCommit": commit, "authorization": auth,
           "primaryComparison": "INTEGRATED_POLICY_MACHINE_READABLE vs BENCHMARK_KOSPI200_PROXY (frozen before run)",
           "aiLayer": "ABSENT in history (no point-in-time analysis); never proxied",
           "readingRule": "a difference is read only where its sign is the same under LAST_TRADE and ZERO", "bounds": {}}
    for rule in RealKRProvider.TERMINAL_RULES:
        p = RealKRProvider(ref, start, terminal=rule)
        months = p.months[first_constructible(p, classes):]
        runs = {v: replay(p, months, v, classes) for v in VARIANTS}
        bench = runs["BENCHMARK_KOSPI200_PROXY"]
        out = {"inputsSha256": p.inputs, "terminalEvents": p.terminalEvents, "variants": {}}
        for v, run in runs.items():
            b = None if v == "BENCHMARK_KOSPI200_PROXY" else bench
            out["variants"][v] = {"full": metrics(run, b),
                                  "last60m": metrics(_slice(run, 60), _slice(bench, 60) if b else None)
                                  if not run.get("blocked") and not bench.get("blocked") else None,
                                  "yearly": yearly(run)}
        res["bounds"][rule] = out
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n")
    return res


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["readiness", "synthetic", "shadow", "dryrun", "execute"])
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--ref", default="origin/signal-history")
    ap.add_argument("--decisions", default=str(HERE / "out-20261209/decisions.json"))
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.mode == "execute":
        execute(a.ref, a.start, Path(a.out) if a.out else None)
        return
    out = {"readiness": lambda: readiness(a.ref), "synthetic": synthetic, "dryrun": lambda: dryrun(a.ref, a.start),
           "shadow": lambda: shadow(Path(a.decisions))}[a.mode]()
    text = json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if a.out:
        Path(a.out).write_text(text)
    else:
        print(text)


if __name__ == "__main__":
    main()
