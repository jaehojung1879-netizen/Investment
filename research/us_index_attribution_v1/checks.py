"""Synthetic checks and saved aggregate identities. No historic inputs required."""

import numpy as np
from pathlib import Path
import pandas as pd
from engine import move, normalize
from signal_lab import select, bounds
from metrics import compare, risk, irr


def test_reset():
    w = np.array([0.3, 0.7])
    price = np.array([2.0, 0.5])
    drift = normalize(w * price)
    # unchanged shares imply re-computed capitalization is exactly the drifted book
    assert np.allclose(move("C", w, drift, w, drift), move("A", w, drift, w, drift))
    assert np.allclose(move("B", w, drift, w, drift), w)
    assert not np.allclose(drift, w)


def test_exit():
    w = np.array([0.4, 0.6, 0.0])
    new = np.array([0.8, 0, 0.2])
    assert np.allclose(move("D", w, w, w, new), [0.4, 0, 0.6])
    assert np.allclose(move("C", w, w, w, new), w)
    assert np.allclose(move("E", w, w, w, new), new)


def test_buffer():
    s = np.arange(25, 0, -1)
    prev = np.zeros(25, bool)
    prev[[5, 6]] = True
    assert np.flatnonzero(select(s, prev, 0)).tolist() == [0, 1, 2, 3, 4]
    assert np.flatnonzero(select(s, prev, 1)).tolist() == [0, 1, 2, 3, 5]


def test_company():
    raw = normalize(np.r_[50.0, 30.0, np.ones(18)])
    base = np.ones(20) / 20
    g = np.arange(20)
    g[0] = 1
    z = bounds(raw, base, g)
    assert np.isclose(z.sum(), 1) and z[:2].sum() <= 0.09000001
    assert bounds(raw[:5], base[:5], None) is None


def test_risk():
    a = np.array([-0.2, 0.25, 0])
    assert np.isclose(risk(a)["mdd"], -0.2) and risk(a)["trough_recovery_m"] == 1
    assert compare(a, a)["p"] is None
    assert np.isclose(
        irr(pd.to_datetime(["2019-01-01", "2020-01-01"]), np.array([100]), 110), 1.1 ** (365.25 / 365) - 1
    )


def test_aggregate():
    p = Path(__file__).parent / "results"
    a = pd.read_csv(p / "effects.csv")
    assert np.allclose(a.hold + a.restore + a["replace"] + a.interaction, a.total, atol=2e-6)
    for filename in ["cohorts", "signals"]:
        a = pd.read_csv(p / (filename + ".csv"))
        assert np.allclose(a.entry_pl + a.continuing_pl + 1, a.gross, atol=2e-6)
        assert (a.double <= a.net).all() and (a.net <= a.gross).all()
        assert np.allclose(a.names_pa + a.retarget_pa, a.one_way_pa, atol=2e-6)


def test_data_boundaries():
    p = Path(__file__).parent / "results"
    a = pd.read_csv(p / "signal_check.csv")
    assert (a.source < a.available).all() and (a.available < a.trade).all()
    q = pd.read_csv(p / "coverage.csv")
    assert len(q) == 159 and (q.public > q.filed).all() and q.n.sum() == 37246
    b = pd.read_csv(p / "etf_check.csv")
    assert len(b) == 6 and b.annual_diff_bp.abs().max() < 0.3 and b.missing.sum() == 0


def test_cohort_clock():
    p = Path(__file__).parent / "results"
    a = pd.read_csv(p / "cohorts.csv")
    assert len(a) == 1440
    assert (a.year + a.months / 12 <= 2025).all()
    assert len(pd.read_csv(p / "incomplete.csv")) + len(a) / 12 == 252
    assert (a[a["mode"] == "A"].one_way_pa == 0).all()
