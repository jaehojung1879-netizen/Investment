"""Value-level input receipt for the live-only FRED candidate path. INACTIVE.

A receipt that names a series and its first/last date and a count cannot tell one set of values from another. This receipt hashes the VALUES
(index and float64 bytes) of every object the model can read, at the moment of fetch, and the same digests are re-checked at every later stage
boundary. A value changed under an unchanged receipt is a HOLD, never a pass.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SCHEMA = "FRED_LIVE_INPUT_RECEIPT_V1"


def series_digest(series):
    if series is None:
        return None
    values = np.ascontiguousarray(pd.to_numeric(series, errors="coerce").to_numpy(dtype="float64"))
    index = np.ascontiguousarray(pd.DatetimeIndex(series.index).asi8.astype("int64"))
    h = hashlib.sha256()
    h.update(str(series.name).encode())
    h.update(index.tobytes())
    h.update(values.tobytes())  # NaN has one canonical bit pattern after to_numeric/float64
    return h.hexdigest()


def frame_digests(frame):
    if frame is None:
        return None
    return {str(c): series_digest(frame[c]) for c in frame.columns}


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class LiveInputs:
    """Exactly the objects the model may read. `benchmarks` maps region -> benchmark ticker."""
    prices: dict
    vix: object
    macro: object
    benchmarks: dict
    availability: dict = field(default_factory=dict)


@dataclass(frozen=True)
class InputReceipt:
    fetched_at: str
    prices: tuple
    vix: object
    macro: tuple
    benchmarks: tuple
    receipt_sha256: str

    def body(self):
        return {"schema": SCHEMA, "fetchedAt": self.fetched_at, "prices": dict(self.prices), "vix": self.vix,
                "macro": dict(self.macro), "benchmarks": dict(self.benchmarks)}


def seal(inputs, fetched_at):
    prices = {t: frame_digests(df) for t, df in sorted(inputs.prices.items())}
    prices = tuple((t, _canonical(d)) for t, d in prices.items())
    macro = tuple(sorted((frame_digests(inputs.macro) or {}).items()))
    bench = tuple(sorted(inputs.benchmarks.items()))
    body = {"schema": SCHEMA, "fetchedAt": fetched_at, "prices": dict(prices), "vix": series_digest(inputs.vix),
            "macro": dict(macro), "benchmarks": dict(bench)}
    return InputReceipt(fetched_at, prices, body["vix"], macro, bench,
                        hashlib.sha256(_canonical(body).encode()).hexdigest())


def verify(inputs, receipt):
    """Re-hash the objects in hand and compare with the receipt. Returns a sorted list of reasons (empty = identical)."""
    reasons = []
    if hashlib.sha256(_canonical(receipt.body()).encode()).hexdigest() != receipt.receipt_sha256:
        reasons.append("RECEIPT_SELF_HASH_MISMATCH")
    if dict(receipt.benchmarks) != dict(sorted(inputs.benchmarks.items())):
        reasons.append("BENCHMARK_MAP_CHANGED_UNDER_RECEIPT")
    sealed_prices = dict(receipt.prices)
    if set(sealed_prices) != set(inputs.prices):
        reasons.append("PRICE_TICKER_SET_CHANGED_UNDER_RECEIPT")
    for ticker, df in inputs.prices.items():
        if ticker in sealed_prices and _canonical(frame_digests(df)) != sealed_prices[ticker]:
            reasons.append(f"PRICE_VALUES_CHANGED_UNDER_RECEIPT:{ticker}")
    if series_digest(inputs.vix) != receipt.vix:
        reasons.append("VIX_VALUES_CHANGED_UNDER_RECEIPT")
    sealed_macro, current = dict(receipt.macro), frame_digests(inputs.macro) or {}
    if set(sealed_macro) != set(current):
        reasons.append("MACRO_COLUMN_SET_CHANGED_UNDER_RECEIPT")
    for name, digest in current.items():
        if name in sealed_macro and sealed_macro[name] != digest:
            reasons.append(f"MACRO_VALUES_CHANGED_UNDER_RECEIPT:{name}")
    return sorted(reasons)
