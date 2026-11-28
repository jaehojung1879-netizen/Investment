"""Frame, label and fit-boundary verification for the live-only candidate path. INACTIVE.

Everything here recomputes from the sealed price/exogenous inputs with the production feature code and compares VALUES. Nothing trusts a
caller's metadata about its own frame, and nothing is inferred from a run that succeeded.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from pipeline import features as F


def rebuild_frame(price, bench, vix, macro, target_horizons):
    """The production feature+target frame for one ticker (same call sequence as pipeline/build.py)."""
    feat = F.build_features(price, benchmark_close=bench, vix=vix, macro=macro)
    return F.add_targets(feat, sorted(set(target_horizons)))


def _same(a, b):
    a, b = np.asarray(a, dtype="float64"), np.asarray(b, dtype="float64")
    return a.shape == b.shape and bool(np.array_equal(a, b, equal_nan=True))


def frame_mismatch(observed, expected, columns):
    """Reasons where `observed` differs from `expected` in index, column set, or any value of `columns`."""
    if not isinstance(observed, pd.DataFrame):
        return ["FRAME_INVALID"]
    if not observed.index.equals(expected.index):
        return ["FRAME_INDEX_DIFFERS_FROM_REBUILD"]
    missing = [c for c in columns if c not in observed.columns]
    if missing:
        return [f"FRAME_COLUMN_MISSING:{c}" for c in missing]
    return [f"FRAME_VALUES_DIFFER_FROM_REBUILD:{c}" for c in columns if not _same(observed[c], expected[c])]


def exogenous_reasons(slot, ticker_is_benchmark, price, bench, vix, plan_dates):
    """No neutral substitution: VIX and (for non-benchmark tickers) the regional benchmark must exist, be finite, vary, and end on the
    registered date. features.build_features would otherwise silently insert VIX=20.0 and rel_ratio=1.0."""
    reasons = []

    def check(name, series, expected_last):
        if series is None or not len(series.dropna()):
            reasons.append(f"{name}_MISSING_NEUTRAL_SUBSTITUTION_REFUSED")
            return
        values = pd.to_numeric(series, errors="coerce").dropna()
        if not np.isfinite(values.to_numpy(dtype="float64")).all() or values.nunique() < 2:
            reasons.append(f"{name}_NONFINITE_OR_CONSTANT")
        if expected_last is None:
            reasons.append(f"{name}_LAST_DATE_UNREGISTERED")
        elif series.dropna().index[-1].date().isoformat() != expected_last:
            reasons.append(f"{name}_LAST_DATE_MISMATCH")

    check("VIX", vix, plan_dates.get("vixLastDate"))
    if not ticker_is_benchmark:
        check("BENCHMARK", bench, plan_dates.get("benchmarkLastDate"))
    return [f"{slot}:{r}" for r in reasons]


def label_reasons(slot, frame, price, horizon, target, registered_horizons):
    """Recompute the forward label for `horizon` from the sealed Close and compare it with the frame's `target` column."""
    close = pd.to_numeric(price["Close"], errors="coerce")
    forward = close.shift(-horizon) / close - 1
    expected = pd.Series(np.nan, index=close.index)
    expected[forward.notna()] = (forward[forward.notna()] > 0).astype(float)
    reasons = []
    if target != f"target_{horizon}d":
        reasons.append("TARGET_NAME_HORIZON_MISMATCH")
    if target not in frame.columns:
        return [f"{slot}:TARGET_MISSING"]
    observed = frame[target].reindex(close.index)
    tail = observed.iloc[len(observed) - horizon:] if horizon > 0 else observed.iloc[0:0]
    if tail.notna().any():
        reasons.append("IMMATURE_TARGET_PRESENT")
    if not _same(observed, expected):
        other = [h for h in registered_horizons if h != horizon and
                 _same(observed, _label(close, h))]
        reasons.append(f"TARGET_LABEL_HORIZON_MISMATCH:{other[0]}" if other else "TARGET_VALUES_DIFFER_FROM_RECOMPUTE")
    return [f"{slot}:{r}" for r in reasons]


def _label(close, h):
    forward = close.shift(-h) / close - 1
    out = pd.Series(np.nan, index=close.index)
    out[forward.notna()] = (forward[forward.notna()] > 0).astype(float)
    return out


def expected_boundary(frame, columns, target, horizon, model_cfg):
    """The arrays current_signal MUST hand to fit / calibration / predict, derived here and not from production's own partition."""
    feat = frame.dropna(subset=columns)
    if feat.empty:
        return None
    train_all = feat.dropna(subset=[target])
    cal_w = model_cfg.calibration_window
    if len(train_all) <= model_cfg.min_train_days + cal_w + horizon:
        return None
    return {"fit": train_all.iloc[: len(train_all) - (cal_w + horizon)], "cal": train_all.iloc[len(train_all) - cal_w:],
            "latest": feat.iloc[[-1]], "columns": list(columns), "target": target, "horizon": horizon}


def boundary_reasons(slot, captured, expected, price_index):
    """Compare what fit / calibrate / predict actually received with the independent expectation, and check embargo and label maturity."""
    if expected is None:
        return [f"{slot}:BOUNDARY_EXPECTATION_UNAVAILABLE"]
    reasons = []
    cols, target, h = expected["columns"], expected["target"], expected["horizon"]
    if len(captured["fit"]) != 1 or len(captured["calibration"]) != 1:
        return [f"{slot}:BOUNDARY_CALL_COUNT"]
    fx, fy = captured["fit"][0]
    cx, cy, tx = captured["calibration"][0]

    def same_xy(x, y, ref):
        return (list(x.columns) == cols and x.index.equals(ref.index) and _same(x.to_numpy(), ref[cols].to_numpy())
                and y.index.equals(ref.index) and _same(y.to_numpy(), ref[target].to_numpy()))

    if not same_xy(fx, fy, expected["fit"]):
        reasons.append("FIT_ARRAYS_DIFFER_FROM_EXPECTED")
    if not same_xy(cx, cy, expected["cal"]):
        reasons.append("CALIBRATION_ARRAYS_DIFFER_FROM_EXPECTED")
    if not (list(tx.columns) == cols and tx.index.equals(expected["latest"].index)
            and _same(tx.to_numpy(), expected["latest"][cols].to_numpy())):
        reasons.append("INFERENCE_ARRAY_DIFFERS_FROM_EXPECTED")
    pos = {d: i for i, d in enumerate(price_index)}
    try:
        last_fit, first_cal = pos[expected["fit"].index[-1]], pos[expected["cal"].index[0]]
        if last_fit + h >= first_cal:
            reasons.append("EMBARGO_VIOLATED_FIT_LABEL_OVERLAPS_CALIBRATION")
        if pos[expected["cal"].index[-1]] + h > len(price_index) - 1:
            reasons.append("CALIBRATION_LABEL_IMMATURE")
        if pos[expected["latest"].index[0]] < pos[expected["cal"].index[-1]]:
            reasons.append("INFERENCE_ROW_BEFORE_CALIBRATION_END")
    except (KeyError, IndexError):
        reasons.append("BOUNDARY_INDEX_NOT_IN_PRICE_CALENDAR")
    return [f"{slot}:{r}" for r in reasons]
