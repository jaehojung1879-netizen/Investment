"""technical-sar-v1: synthetic data only. No real price is read here."""
import numpy as np
import pandas as pd
import pytest

from pipeline import technical_sar_v1 as T


def _walk(n=600, seed=1):
    rng = np.random.default_rng(seed)
    _, h, lo, c = T.synthetic_ohlc(rng, n, 3, 0.2)
    return h, lo, c


def test_hand_computed_long_trend_and_reversal():
    # bars 0,1 set a long start: SAR0 = min(low0, low1) = 9, EP = high1 = 11
    high = [10, 11, 12, 13, 12.5, 9.0]
    low = [9, 10, 11, 12, 11.5, 8.0]
    out = T.wilder_sar(high, low)
    s = out["sar"][:, 0]
    # t=2: 9 + .02*(11-9) = 9.04, clamp to min(low1, low0)=9 -> 9.0; high 12 > EP -> EP 12, AF .04
    assert s[2] == pytest.approx(9.0)
    # t=3: 9 + .04*(12-9) = 9.12, clamp min(11,10) -> 9.12; high 13 -> EP 13, AF .06
    assert s[3] == pytest.approx(9.12)
    # t=4: 9.12 + .06*(13-9.12) = 9.3528, clamp min(12, 11) -> 9.3528; no new high
    assert s[4] == pytest.approx(9.3528)
    # t=5: 9.3528 + .06*(13-9.3528) = 9.571632; low 8 < SAR -> first reversal (short), new SAR = EP 13
    assert s[5] == pytest.approx(9.571632)
    assert out["reversal"][5, 0] == T.SHORT
    assert out["state"][5, 0] == T.SHORT
    assert out["ep"][5, 0] == pytest.approx(8.0)
    assert out["af"][5, 0] == pytest.approx(T.AF_START)
    # before the first reversal the state is warm-up
    assert (out["state"][:5, 0] == T.WARMUP).all()


def test_sar_respects_the_bars_it_was_built_from():
    h, lo, _ = _walk()
    out = T.wilder_sar(h, lo)
    st, s, rev = out["state"], out["sar"], out["reversal"]
    for t in range(3, len(h)):
        for j in range(h.shape[1]):
            prev = st[t - 1, j]
            if prev == T.LONG:
                assert s[t, j] <= min(lo[t - 1, j], lo[t - 2, j]) + 1e-12
                assert (rev[t, j] == T.SHORT) == (lo[t, j] < s[t, j])
            elif prev == T.SHORT:
                assert s[t, j] >= max(h[t - 1, j], h[t - 2, j]) - 1e-12
                assert (rev[t, j] == T.LONG) == (h[t, j] > s[t, j])
    af = out["af"][np.isfinite(out["af"])]
    assert af.min() >= T.AF_START - 1e-12 and af.max() <= T.AF_MAX + 1e-12


def test_no_future_bar_changes_the_past():
    h, lo, _ = _walk(400, seed=7)
    full = T.wilder_sar(h, lo)
    h2, lo2 = h.copy(), lo.copy()
    h2[300:] *= 3.0
    lo2[300:] *= 0.2
    part = T.wilder_sar(h2, lo2)
    for key in ("sar", "state", "reversal"):
        np.testing.assert_array_equal(np.nan_to_num(full[key][:300]), np.nan_to_num(part[key][:300]))


def test_column_vectorisation_equals_one_at_a_time():
    h, lo, _ = _walk(300, seed=3)
    together = T.wilder_sar(h, lo)
    for j in range(h.shape[1]):
        alone = T.wilder_sar(h[:, j], lo[:, j])
        np.testing.assert_array_equal(together["state"][:, j], alone["state"][:, 0])


def test_a_gap_stops_the_series_instead_of_bridging():
    h, lo, _ = _walk(200, seed=5)
    h[100, 0] = np.nan
    out = T.wilder_sar(h, lo)
    assert np.isnan(out["sar"][100:, 0]).all()
    assert (out["state"][100:, 0] == T.WARMUP).all()
    assert np.isfinite(out["sar"][150:, 1]).all()


def test_high_below_low_is_refused():
    with pytest.raises(ValueError):
        T.wilder_sar([1, 2, 3], [1, 2.5, 2])


def test_readiness_reads_no_forward_outcome_and_counts_events():
    h, lo, c = _walk(1300, seed=11)
    idx = pd.bdate_range("2010-01-01", periods=1300)
    frame = pd.DataFrame({"High": h[:, 0], "Low": lo[:, 0], "Close": c[:, 0]}, index=idx)
    r = T.assert_outcome_free(T.readiness(frame))
    assert r["upReversals"] > 0 and r["downReversals"] > 0
    assert abs(r["upReversals"] - r["downReversals"]) <= 1
    total = sum(v["up"] + v["down"] for v in r["eventsByYear"].values())
    assert total == r["upReversals"] + r["downReversals"]


def test_readiness_output_guard_refuses_outcome_keys():
    with pytest.raises(ValueError):
        T.assert_outcome_free({"a": {"forwardReturn20": 0.1}})


def test_cost_drag_arithmetic():
    assert T.cost_drag(10, 0.0008, 0.00083) == pytest.approx(0.0163)
    assert T.cost_drag(10, 0.0008, 0.00083, stress=2.0) == pytest.approx(0.0326)


def test_state_spread_is_centred_under_the_null():
    res = T.null_power_time_series(1500, 0.18, sims=100, seed=1)
    assert abs(res["nullMean"]) < 3 * res["nullSd"] / np.sqrt(res["sims"]) + 0.01
    assert res["mde80"] == pytest.approx(2.80 * res["nullSd"], rel=1e-3)


def test_spec_states_no_authorization_and_the_module_parameters():
    import json
    from pathlib import Path
    spec = json.loads((Path(__file__).resolve().parents[1] / "docs/research-program/proposals/technical-sar-v1.json").read_text())
    assert spec["historicalExecutionAuthorized"] is False
    assert spec["status"] == "PREREGISTERED_NOT_AUTHORIZED"
    assert spec["sar"]["noParameterSearch"] is True
    assert "0.02" in spec["sar"]["definition"] and "0.20" in spec["sar"]["definition"]
    assert (T.AF_START, T.AF_STEP, T.AF_MAX) == (0.02, 0.02, 0.20)


def test_runner_has_no_execute_mode():
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, str(root / "scripts/run_technical_sar_v1.py"), "execute"], capture_output=True, text=True)
    assert run.returncode != 0 and "no execute mode" in (run.stderr + run.stdout)
