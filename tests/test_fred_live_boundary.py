"""Synthetic end-to-end regression for the live-only candidate path (receipt -> census -> features -> fit/calibrate/infer -> publish).

Real production feature and model code run on invented prices; the provider is never contacted and nothing is written.
"""
import numpy as np
import pandas as pd

from operations.fred_live_v1 import census, receipt, verify
from operations.fred_live_v1.live_run import run_live
from pipeline import fred_resilience as fr
from pipeline.config import ModelConfig

SERIES = {"Treasury_10Y": "DGS10", "Yield_Curve": "T10Y2Y"}
MODEL_CFG = ModelConfig(min_train_days=60, calibration_window=50)
CORE, HORIZONS, TRADE_H = ["AAA"], [5, 10], 3
UNIVERSE = ["AAA", "BBB", "SPY"]
POLICY = {"maxStalenessDays": 7, "minOverlapObservations": 3, "latestAllowedTrainingStart": "2030-01-01"}


def _walk(seed, n, base, vol):
    rng = np.random.default_rng(seed)
    return base * np.exp(np.cumsum(rng.normal(0, vol, n)))


def _price(seed, days):
    close = pd.Series(_walk(seed, len(days), 100.0, 0.01), index=days)
    rng = np.random.default_rng(seed + 1)
    return pd.DataFrame({"Open": close * 0.999, "High": close * 1.01, "Low": close * 0.99, "Close": close,
                         "Volume": rng.integers(1_000_000, 2_000_000, len(days)).astype(float)}, index=days)


def world(n=420):
    days = pd.bdate_range("2024-01-01", periods=n)
    prices = {"AAA": _price(1, days), "BBB": _price(2, days), "SPY": _price(3, days)}
    vix = pd.Series(_walk(4, n, 20.0, 0.02), index=days, name="VIX")
    macro = pd.DataFrame({"Treasury_10Y": _walk(5, n, 3.0, 0.003), "Yield_Curve": np.cos(np.arange(n) / 30.0) * 0.5}, index=days)
    records = {k: {"status": "OK", "seriesId": v, "firstValidDate": days[0].date().isoformat(),
                   "lastValidDate": days[-1].date().isoformat(), "validObservations": n} for k, v in SERIES.items()}
    inputs = receipt.LiveInputs(prices=prices, vix=vix, macro=macro, benchmarks={"US": "SPY"}, availability=fr.availability(records, SERIES))
    return inputs, days[-1].date().isoformat()


def region_of(_ticker):
    return "US"


def run(inputs, last, *, slots=None, digest="auto", horizons=HORIZONS, exo="auto", seal=None, **kw):
    derived = census.derive_slots(core=CORE, horizons=HORIZONS, trade_horizon=TRADE_H, universe_tickers=UNIVERSE, region_of=region_of)
    slots = derived if slots is None else slots
    reg = census.plan_digest(derived) if digest == "auto" else digest
    sealed = seal or receipt.seal(inputs, "2026-01-01T00:00:00+00:00")
    if exo == "auto":
        spy_last = inputs.prices["SPY"]["Close"].dropna().index[-1].date().isoformat()
        exo = {t: {"vixLastDate": inputs.vix.dropna().index[-1].date().isoformat() if inputs.vix is not None and len(inputs.vix.dropna()) else None,
                   "benchmarkLastDate": spy_last} for t in UNIVERSE}
    return run_live(inputs=inputs, input_receipt=sealed, slots=slots, derived_slots=derived, registered_plan_digest=reg,
                    model_version="registered", now_utc=pd.Timestamp("2026-01-01", tz="UTC"), core=CORE, horizons=horizons,
                    trade_horizon=TRADE_H, model_cfg=MODEL_CFG, fred_series=SERIES, coverage_policy=POLICY, exogenous_dates=exo,
                    region_of=region_of, completed_session_fn=lambda region, now: last, **kw)


def test_census_is_derived_not_observed():
    slots = census.derive_slots(core=CORE, horizons=HORIZONS, trade_horizon=TRADE_H, universe_tickers=UNIVERSE, region_of=region_of)
    assert len(slots) == len(UNIVERSE) + len(CORE) * len(HORIZONS)
    assert "US:AAA:5:core" in slots and "US:AAA:3:screen" in slots


def test_complete_synthetic_world_publishes_every_planned_slot():
    inputs, last = world()
    out = run(inputs, last)
    assert out["status"] == "REGISTERED_INPUTS_OBSERVED", out["globalReasons"] or out["held"]
    assert out["publishedSlots"] == out["plannedSlots"] == 5
    assert out["writerAuthorized"] is False and out["productionEffect"] == "NONE"
    assert all(r["asOf"] == last for r in out["records"])


def test_macro_value_change_under_same_receipt_holds_everything():
    inputs, last = world()
    sealed = receipt.seal(inputs, "t")
    inputs.macro.iloc[100, 0] += 0.5            # same dates, same count, same first/last: only a value moved
    out = run(inputs, last, seal=sealed)
    assert out["status"] == "HOLD_ALL" and not out["records"]
    assert any("MACRO_VALUES_CHANGED_UNDER_RECEIPT:Treasury_10Y" in r for r in out["globalReasons"])


def test_price_and_vix_value_changes_under_receipt_hold():
    inputs, last = world()
    sealed = receipt.seal(inputs, "t")
    inputs.prices["BBB"].iloc[50, 3] *= 1.01
    inputs.vix.iloc[10] += 1.0
    out = run(inputs, last, seal=sealed)
    assert out["status"] == "HOLD_ALL"
    assert any("PRICE_VALUES_CHANGED_UNDER_RECEIPT:BBB" in r for r in out["globalReasons"])
    assert any("VIX_VALUES_CHANGED_UNDER_RECEIPT" in r for r in out["globalReasons"])


def test_plan_and_observation_shrunk_together_is_refused_by_registered_digest():
    inputs, last = world()
    derived = census.derive_slots(core=CORE, horizons=HORIZONS, trade_horizon=TRADE_H, universe_tickers=UNIVERSE, region_of=region_of)
    smaller = {k: v for k, v in derived.items() if k != "US:AAA:10:core"}
    out = run(inputs, last, slots=smaller, digest=census.plan_digest(smaller))   # even a digest that matches the shrunk plan
    assert out["status"] == "HOLD_ALL"
    assert "PLAN_DIFFERS_FROM_CONFIG_DERIVATION" in out["globalReasons"]
    unregistered = run(inputs, last, digest=None)
    assert "PLAN_DIGEST_UNREGISTERED" in unregistered["globalReasons"] and unregistered["status"] == "HOLD_ALL"


def test_missing_vix_is_not_replaced_by_the_neutral_constant():
    inputs, last = world()
    no_vix = receipt.LiveInputs(prices=inputs.prices, vix=None, macro=inputs.macro, benchmarks=inputs.benchmarks, availability=inputs.availability)
    out = run(no_vix, last)
    assert out["publishedSlots"] == 0 and out["status"] == "HOLD_ALL"
    assert all(any("VIX_MISSING_NEUTRAL_SUBSTITUTION_REFUSED" in r for r in h["reasons"]) for h in out["held"])


def test_missing_benchmark_holds_non_benchmark_slots_only():
    inputs, last = world()
    prices = {k: v for k, v in inputs.prices.items() if k != "SPY"}
    no_bench = receipt.LiveInputs(prices=prices, vix=inputs.vix, macro=inputs.macro, benchmarks=inputs.benchmarks, availability=inputs.availability)
    derived_exo = {t: {"vixLastDate": last, "benchmarkLastDate": last} for t in UNIVERSE}
    out = run(no_bench, last, exo=derived_exo, seal=receipt.seal(no_bench, "t"))
    reasons = {h["slot"]: h["reasons"] for h in out["held"]}
    assert any("BENCHMARK_MISSING_NEUTRAL_SUBSTITUTION_REFUSED" in r for r in reasons["US:AAA:3:screen"])
    assert out["publishedSlots"] == 0             # SPY's own slot has no price either
    assert "PRICE_MISSING" in reasons["US:SPY:3:screen"]


def test_partial_hold_suppresses_only_the_affected_slot_and_etf_path_still_runs():
    inputs, last = world()
    prices = dict(inputs.prices)
    prices["BBB"] = prices["BBB"].iloc[:-2]      # BBB lacks the completed session
    mod = receipt.LiveInputs(prices=prices, vix=inputs.vix, macro=inputs.macro, benchmarks=inputs.benchmarks, availability=inputs.availability)
    calls = []
    out = run(mod, last, seal=receipt.seal(mod, "t"), etf_path=lambda: calls.append(1) or {"status": "UNCHANGED"})
    held = {h["slot"] for h in out["held"]}
    assert held == {"US:BBB:3:screen"} and out["status"] == "PARTIAL_HOLD"
    assert out["publishedSlots"] == 4 and calls == [1] and out["independentEtfPath"] == {"status": "UNCHANGED"}
    assert all("probUp" not in h and "modelId" not in h for h in out["held"])


def test_hold_all_still_runs_etf_path_and_publishes_no_probability():
    inputs, last = world()
    calls = []
    out = run(inputs, last, digest=None, etf_path=lambda: calls.append(1) or {"status": "UNCHANGED"})
    assert out["status"] == "HOLD_ALL" and out["records"] == [] and calls == [1]


def test_unfinished_region_session_holds():
    inputs, last = world()
    earlier = (pd.Timestamp(last) - pd.Timedelta(days=3)).date().isoformat()
    out = run(inputs, earlier)
    assert out["publishedSlots"] == 0 and all("PRICE_AFTER_COMPLETED_SESSION" in h["reasons"] for h in out["held"])


def test_label_substitution_and_immature_targets_are_detected():
    inputs, _ = world()
    price = inputs.prices["AAA"]
    frame = verify.rebuild_frame(price, inputs.prices["SPY"]["Close"], inputs.vix, inputs.macro, [3, 5, 10])
    assert verify.label_reasons("s", frame, price, 10, "target_10d", [3, 5, 10]) == []
    wrong = frame.copy()
    wrong["target_10d"] = wrong["target_5d"]                     # a 5-day label under the 10-day name
    assert any("TARGET_LABEL_HORIZON_MISMATCH:5" in r for r in verify.label_reasons("s", wrong, price, 10, "target_10d", [3, 5, 10]))
    immature = frame.copy()
    immature.iloc[-1, immature.columns.get_loc("target_10d")] = 1.0
    assert any("IMMATURE_TARGET_PRESENT" in r for r in verify.label_reasons("s", immature, price, 10, "target_10d", [3, 5, 10]))
    assert any("TARGET_NAME_HORIZON_MISMATCH" in r for r in verify.label_reasons("s", frame, price, 10, "target_5d", [3, 5, 10]))


def test_frame_value_swap_is_detected_against_independent_rebuild():
    inputs, _ = world()
    price = inputs.prices["AAA"]
    expected = verify.rebuild_frame(price, inputs.prices["SPY"]["Close"], inputs.vix, inputs.macro, [3])
    cols = [c for c in expected.columns if not c.startswith(("target_", "forward_"))]
    assert verify.frame_mismatch(expected.copy(), expected, cols) == []
    swapped = expected.copy()
    swapped["momentum_20d"] = swapped["momentum_20d"] * 1.0001
    assert verify.frame_mismatch(swapped, expected, cols) == ["FRAME_VALUES_DIFFER_FROM_REBUILD:momentum_20d"]
    neutral = verify.rebuild_frame(price, None, None, inputs.macro, [3])    # what features.py builds with defaults
    assert any("rel_ratio" in r or "vix" in r for r in verify.frame_mismatch(neutral, expected, cols))


def test_fit_boundary_detects_arrays_that_differ_from_expectation(monkeypatch):
    inputs, _ = world()
    price = inputs.prices["AAA"]
    frame = verify.rebuild_frame(price, inputs.prices["SPY"]["Close"], inputs.vix, inputs.macro, [3])
    cols = fr.reference_feature_columns(SERIES)
    from operations.fred_live_v1 import boundary
    from pipeline import model as M
    with boundary.record() as captured:
        M.current_signal(frame, cols, "target_3d", MODEL_CFG)
    exp = verify.expected_boundary(frame, cols, "target_3d", 3, MODEL_CFG)
    assert verify.boundary_reasons("s", captured, exp, price.index) == []
    shifted = {**captured, "calibration": [(captured["calibration"][0][0].iloc[1:], *captured["calibration"][0][1:])]}
    assert any("CALIBRATION_ARRAYS_DIFFER_FROM_EXPECTED" in r for r in verify.boundary_reasons("s", shifted, exp, price.index))
    assert M._new_model.__name__ == "_new_model"                # patches are removed after the call


def test_signal_computed_on_altered_arrays_holds_the_slot():
    inputs, last = world()
    from pipeline import model as M

    def tampered(frame, cols, target, cfg):
        frame = frame.copy()
        frame[cols[0]] = frame[cols[0]] * 1.001                 # model sees different features than the verified frame
        return M.current_signal(frame, cols, target, cfg)

    out = run(inputs, last, signal_fn=tampered)
    assert out["publishedSlots"] == 0
    assert all("FIT_ARRAYS_DIFFER_FROM_EXPECTED" in h["reasons"] for h in out["held"])


def test_no_production_module_imports_the_candidate():
    import pathlib
    offenders = [p for p in pathlib.Path("pipeline").glob("*.py") if "fred_live_v1" in p.read_text()]
    assert offenders == []


def test_supplied_production_frame_with_swapped_values_holds_its_slots():
    inputs, last = world()
    good = {t: verify.rebuild_frame(inputs.prices[t], None if t == "SPY" else inputs.prices["SPY"]["Close"], inputs.vix, inputs.macro, [3, 5, 10])
            for t in UNIVERSE}
    assert run(inputs, last, supplied_frames=good)["status"] == "REGISTERED_INPUTS_OBSERVED"
    bad = {t: f.copy() for t, f in good.items()}
    bad["BBB"]["rsi_14"] = bad["BBB"]["rsi_14"].fillna(50.0) + 0.01
    out = run(inputs, last, supplied_frames=bad)
    assert {h["slot"] for h in out["held"]} == {"US:BBB:3:screen"} and out["status"] == "PARTIAL_HOLD"
