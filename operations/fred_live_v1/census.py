"""Independent model-slot census for the live-only candidate path. INACTIVE.

The census is derived from the configuration and the resolved universe BEFORE anything is fetched or fitted, and its digest must be
registered by the owner outside this module. It is never read back from a run: a plan reduced together with its observations, or the
successful subset of slots, cannot reproduce a registered digest.

Slot structure mirrors pipeline/build.py (read, not imported): every ticker gets one `screen` fit at the trade horizon; every core ticker also
gets one `core` fit per configured horizon.
"""
from __future__ import annotations

import hashlib
import json

SCREEN, CORE = "screen", "core"


def slot_id(region, ticker, horizon, path):
    return f"{region}:{ticker}:{horizon}:{path}"


def derive_slots(*, core, horizons, trade_horizon, universe_tickers, region_of):
    """slot id -> {ticker, region, horizon, path, target}. Deterministic; independent of any run result."""
    tickers = list(dict.fromkeys(list(universe_tickers) + list(core)))
    slots = {}
    for ticker in tickers:
        region = region_of(ticker)
        slots[slot_id(region, ticker, trade_horizon, SCREEN)] = {
            "ticker": ticker, "region": region, "horizon": int(trade_horizon), "path": SCREEN,
            "target": f"target_{int(trade_horizon)}d"}
    for ticker in dict.fromkeys(core):
        region = region_of(ticker)
        for h in horizons:
            slots[slot_id(region, ticker, h, CORE)] = {
                "ticker": ticker, "region": region, "horizon": int(h), "path": CORE, "target": f"target_{int(h)}d"}
    return slots


def plan_digest(slots):
    body = {k: [v["ticker"], v["region"], v["horizon"], v["path"], v["target"]] for k, v in sorted(slots.items())}
    return hashlib.sha256(json.dumps(body, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def verify_plan(slots, *, derived, registered_digest):
    """Global reasons. `slots` is the plan the caller intends to run; `derived` is derive_slots(...) from configuration alone."""
    reasons = []
    if not slots:
        return ["MODEL_PLAN_UNSET"]
    if registered_digest is None:
        reasons.append("PLAN_DIGEST_UNREGISTERED")
    elif plan_digest(slots) != registered_digest:
        reasons.append("PLAN_DIGEST_MISMATCH")
    if set(slots) != set(derived) or plan_digest(slots) != plan_digest(derived):
        reasons.append("PLAN_DIFFERS_FROM_CONFIG_DERIVATION")
    return reasons
