"""Pure formation/price caches and an R5 parity harness using invented data only."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from . import backtest_runner as legacy

MARKET, QUANT, LEG_BLOCK, MIX = legacy.VARIANTS


class PrefixPrices:
    """Index split candidates once and expose them only when the original prefix can confirm them."""

    def __init__(self, frame, krx=legacy.BUILD.KP):
        self.index = frame.index
        self.close = pd.to_numeric(frame["Close"], errors="coerce").to_numpy(float)
        self.events = []
        if "ListedShares" not in frame or len(frame) <= krx.LIQUIDATION_SESSIONS + 1:
            return
        shares = pd.to_numeric(frame["ListedShares"], errors="coerce").to_numpy(float)
        prior, now = shares[:-1], shares[1:]
        moves = np.flatnonzero(np.isfinite(prior) & np.isfinite(now) & (prior > 0) & (prior != now)) + 1
        registry = [(where, shares[where] / shares[where - 1]) for where in moves]
        before, after = self.close[:-1], self.close[1:]
        ratios = np.divide(before, after, out=np.zeros(len(before)),
                           where=(before > 0) & np.isfinite(before) & (after > 0) & np.isfinite(after))
        width = (1 + krx.SPLIT_RATIO_TOL) * (1 + 1e-12)
        possible = np.zeros(len(ratios), dtype=bool)
        for ratio in krx.CLEAN_SPLIT_RATIOS:
            possible |= (ratios >= ratio / width) & (ratios <= ratio * width)
        for pos in np.flatnonzero(possible) + 1:
            ratio = krx.nearest_clean_ratio(ratios[pos - 1])
            if ratio is None:
                continue
            witness = next((where for where, mult in registry
                            if krx._registry_confirms([(where, mult)], self.index, pos, ratio)), None)
            if witness is not None:
                self.events.append((pos, max(pos + krx.LIQUIDATION_SESSIONS, witness), ratio))

    def period(self, start, end):
        a, b = self.index.get_indexer([start, end])
        if a < 0 or b < a or not (self.close[a] > 0 and self.close[b] > 0):
            return None
        # The start bar's split is already reflected in the printed starting price.
        factors = [ratio for pos, visible, ratio in self.events if a < pos and visible <= b]
        return self.close[b] * float(np.prod(factors)) / self.close[a] - 1


class TargetCache:
    """One immutable provider; shared date-specific economic inputs and untransformed target sets."""

    def __init__(self, provider, classes):
        self.provider = provider
        self.classes = classes
        self.cache = {}
        self.counts = Counter()

    def targets(self, month, variant):
        if month not in self.cache:
            # Build the whole date while its date-specific constants are active.
            chars = self.provider.chars(month)
            self.counts["targetComponentBuilds"] += 3
            books = {v: legacy.target_weights(chars, v, self.classes) for v in (MARKET, QUANT, LEG_BLOCK)}
            alpha = legacy.CORE_WEIGHT_E
            mixed = {t: alpha * w for t, w in books[MARKET].items()}
            for t, w in books[LEG_BLOCK].items():
                mixed[t] = mixed.get(t, 0.0) + (1 - alpha) * w
            self.cache[month] = {**books, MIX: mixed}
        return self.cache[month][variant]


@dataclass(frozen=True)
class PeriodPrice:
    ordinary: float | None
    last_sale: float | None = None
    terminates_in_r5: bool = False

    def policy(self, rule):
        if not self.terminates_in_r5:
            return self.ordinary
        if rule == "LAST_TRADE":
            return self.last_sale
        return -1.0 if rule == "ZERO" else None


class SyntheticR5Inputs:
    """Compatibility harness only. The archived R5 terminal convention is intentionally isolated here."""

    def __init__(self, provider):
        if not isinstance(provider, SyntheticVenue):
            raise ValueError("Archived R5 parity accepts invented bars only")
        self.p = provider
        self.targets = TargetCache(provider, provider.classes)
        self._dates = {}
        self._status = {}
        self._prices = {}
        self._period = {}
        self.counts = Counter()

    def date(self, month):
        if month not in self._dates:
            self._dates[month] = pd.Timestamp(self.p.exec_date(month))
        return self._dates[month]

    def status(self, ticker, month):
        k = (ticker, month)
        if k not in self._status:
            self._status[k] = self.p.exec_status(ticker, month)
        return self._status[k]

    def period(self, ticker, month, next_month):
        k = (ticker, month, next_month)
        if k not in self._period:
            self.counts["uniquePriceRequests"] += 1
            a = self.p.mark_date(ticker, self.date(month))
            b = self.p.mark_date(ticker, self.date(next_month))
            if ticker not in self._prices:
                self._prices[ticker] = PrefixPrices(self.p.frames[ticker])
            price = self._prices[ticker]
            if a is None:
                ans = PeriodPrice(None)
            elif b is None:
                ans = PeriodPrice(None, price.period(a, price.index[-1]), True)
            else:
                ans = PeriodPrice(price.period(a, b))
            self._period[k] = ans
        return self._period[k]

    def exec_status(self, ticker, month):
        return self.status(ticker, month)


def _synthetic_path(shared, months, variant, rule):
    """Same numeric convention as the archived R5 diagnostic, for parity on invented data."""
    nav, held, path, turns, costs, eff_n, max_w = 1.0, {}, [], [], [], [], []
    for t, nxt in zip(months[:-1], months[1:]):
        held = {k: v for k, v in held.items() if shared.status(k, t) != "TERMINATED"}
        weights = legacy.executable_weights(shared, t, shared.targets.targets(t, variant), held)
        c = legacy.trade_cost(held, weights, t)
        r = {k: shared.period(k, t, nxt).policy(rule) for k in weights}
        misses = sorted(k for k, amt in weights.items() if amt > 0 and r[k] is None)
        result = {"variant": variant, "path": path, "turnover": turns, "cost": costs,
                  "effectiveN": eff_n, "maxWeight": max_w}
        if misses:
            return {**result, "blocked": True, "firstFailure": {"month": t, "next": nxt, "names": misses}}
        turns.append(legacy.BUILD.turnover(held, weights))
        costs.append(c)
        eff_n.append(1 / sum(x * x for x in weights.values()))
        max_w.append(max(weights.values()))
        gross = sum(w * r[k] for k, w in weights.items())
        nav *= (1 - c) * (1 + gross)
        path.append({"month": nxt, "nav": nav, "ret": (1 - c) * (1 + gross) - 1, "grossRet": gross, "cost": c})
        held = {k: w * (1 + r[k]) / (1 + gross) for k, w in weights.items()}
    return {"variant": variant, "blocked": False, "path": path, "turnover": turns, "cost": costs,
            "effectiveN": eff_n, "maxWeight": max_w}


class SyntheticVenue(legacy.RealKRProvider):
    """Same baseline methods and different execution states, with deterministic artificial bars."""

    def __init__(self, n=18, months=8):
        self.terminalEvents = []
        self.classes = {"TEST06": "BANK"}
        self.calendar = pd.bdate_range("2019-01-01", periods=months * 23 + 4)
        self.months = [str(d.date()) for d in self.calendar[2:months * 23:23]]
        self.counts = Counter()
        rng = np.random.default_rng(421)
        self.frames = {}
        self.universe, self.data = {}, {}
        for i in range(n):
            price = 350 * np.cumprod(1 + rng.uniform(-.02, .02, len(self.calendar)))
            share = np.full(len(price), 10.0)
            if i % 5 == 0:
                price[26:] /= 2
                share[29:] *= 2
            f = pd.DataFrame({"Close": price, "ListedShares": share}, index=self.calendar)
            if i == 1:
                f = f.iloc[:56]
            if i == 2:
                f = f.drop(self.calendar[49:63])
            self.frames[f"TEST{i:02}"] = f
        for date in self.months:
            self.data[date] = pd.DataFrame([
                {"ticker": t, "common": True, "marketCap": (i + 3) * 5e11, "ocf_me": rng.normal(),
                 "ope_be": rng.normal(), "ret_12_1": 3.0 if i == 1 else rng.normal()}
                for i, t in enumerate(self.frames)])
            self.universe[date] = [{"ticker":t} for t in self.frames]

    def chars(self, month):
        self.counts["characteristicRequests"] += 1
        return self.data[month]

    def returns(self, month, month_next, names=None):
        self.counts["priceRequestsIncludingUnheld"] += len(self.frames.keys() | (names or set()))
        return super().returns(month, month_next, names)


def synthetic_check(n, months):
    started = perf_counter()
    baseline = {}
    old = Counter()
    for rule in legacy.RealKRProvider.TERMINAL_RULES:
        p = SyntheticVenue(n, months)
        p.terminal = rule
        baseline.update({(rule, v):legacy.replay(p, p.months, v, p.classes) for v in legacy.VARIANTS})
        old.update(p.counts)
    legacy_runtime = perf_counter() - started
    started = perf_counter()
    p = SyntheticVenue(n, months)
    shared = SyntheticR5Inputs(p)
    actual = {(rule, v):_synthetic_path(shared, p.months, v, rule)
              for rule in legacy.RealKRProvider.TERMINAL_RULES for v in legacy.VARIANTS}
    cached_runtime = perf_counter() - started
    metric_started = perf_counter()
    max_error = 0
    for key, old_run in baseline.items():
        new = actual[key]
        assert old_run["blocked"] == new["blocked"]
        assert old_run.get("firstFailure") == new.get("firstFailure")
        assert [r["month"] for r in old_run["path"]] == [r["month"] for r in new["path"]]
        compare = [(a[field], b[field]) for a, b in zip(old_run["path"], new["path"], strict=True)
                   for field in ("nav", "cost", "ret", "grossRet")]
        for field in ("cost", "turnover", "effectiveN", "maxWeight"):
            compare.extend(zip(old_run[field], new[field], strict=True))
        max_error = max(max_error, max((abs(a-b) for a,b in compare), default=0))
        legacy.metrics(new)
    assert max_error <= 1e-10
    return {"tag": "SYNTHETIC_ONLY", "cells":len(actual), "securities": n, "months":months,
            "maxAbsoluteError":max_error, "legacyOperations":old, "cachedOperations":dict(
                **p.counts, **shared.counts, **shared.targets.counts),
            "legacySeconds":legacy_runtime, "cachedSeconds":cached_runtime,
            "validationAndMetricsSeconds":perf_counter() - metric_started,
            "blockedCells":sum(r["blocked"] for r in actual.values())}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--names", type=int, default=32)
    p.add_argument("--months", type=int, default=12)
    args = p.parse_args()
    result = synthetic_check(args.names, args.months)
    with args.out.open("x") as fh:
        json.dump(result, fh, indent=2, allow_nan=False)
        fh.write("\n")


if __name__ == "__main__":
    main()
