"""ER-G1 synthetic checks. No SPF bytes, realizations or prices are read."""
import json
import math

import numpy as np
import pytest

from research.narrative_intelligence.expectation_revision import er_core


def test_protocol_constants_and_hash_free_load():
    protocol = er_core.load_protocol()
    assert protocol["status"] == "FROZEN_BEFORE_REVISION_VALUES_COMPUTED"
    assert protocol["decisionRule"]["KEEP"].startswith("Q1 >= 0.25")


def test_protocol_drift_is_refused():
    protocol = json.loads(er_core.PROTOCOL.read_text(encoding="utf-8"))
    protocol["definitions"]["unchangedBandPp"] = 0.1
    with pytest.raises(ValueError, match="PROTOCOL_CONSTANT_DRIFT"):
        er_core.check_protocol_constants(protocol)


def test_growth_requires_positive_finite_levels():
    assert er_core.growth(101.0, 100.0) == pytest.approx(100 * (1.01 ** 4 - 1))
    for bad in (None, 0.0, -1.0, float("nan"), float("inf"), "100"):
        assert er_core.growth(bad, 100.0) is None
        assert er_core.growth(100.0, bad) is None


def test_codex_synthetic_decomposition_reproduced():
    # ER-G0 design check: old A1 B3 C5, new A2 B4 D10.
    early = {1: 1.0, 2: 3.0, 3: 5.0}
    late = {1: 2.0, 2: 4.0, 4: 10.0}
    d = er_core.decompose(early, late, {1, 2, 3}, {1, 2, 4})
    assert d["total"] == pytest.approx(7 / 3)
    assert d["revision"] == pytest.approx(1.0)
    assert d["entry"] == pytest.approx(7 / 3)
    assert d["exit"] == pytest.approx(-1.0)
    assert d["itemNew"] == 0 and d["itemDrop"] == 0
    assert d["exactIdentity"] and abs(d["floatResidual"]) < 1e-12


def test_item_nonresponse_is_separated_from_panel_turnover():
    # ID 3 is in both rosters but answers only late; ID 4 answers only early.
    early = {1: 1.0, 2: 2.0, 4: 8.0, 5: 0.5}
    late = {1: 1.5, 2: 2.5, 3: 6.0, 6: -1.0}
    d = er_core.decompose(early, late, {1, 2, 3, 4, 5}, {1, 2, 3, 4, 6})
    assert d["n"] == {"A0": 4, "A1": 4, "P0": 5, "P1": 5, "C": 2, "itemNew": 1, "itemDrop": 1,
                      "entrantsValid": 1, "exitsValid": 1, "union": 6}
    assert d["revision"] == pytest.approx(0.5)
    assert d["itemNew"] == pytest.approx((1.5 + 2.5 + 6.0) / 3 - 2.0)
    assert d["itemDrop"] == pytest.approx(-((1 + 2 + 8) / 3 - 1.5))
    assert d["exactIdentity"]
    assert d["total"] == pytest.approx(d["revision"] + d["composition"])


def test_exact_identity_on_random_floats():
    rng = np.random.default_rng(7)
    for _ in range(50):
        ids0 = set(rng.choice(60, 40, replace=False).tolist())
        ids1 = set(rng.choice(60, 40, replace=False).tolist())
        early = {i: float(rng.normal(2, 3)) for i in ids0 if rng.random() < 0.9}
        late = {i: float(rng.normal(2, 3)) for i in ids1 if rng.random() < 0.9}
        if not set(early) & set(late):
            continue
        d = er_core.decompose(early, late, ids0, ids1)
        assert d["exactIdentity"] and abs(d["floatResidual"]) < 1e-12


def test_empty_matched_and_outside_roster_refused():
    with pytest.raises(ValueError, match="EMPTY_MATCHED"):
        er_core.decompose({1: 1.0}, {2: 1.0}, {1}, {2})
    with pytest.raises(ValueError, match="VALID_OUTSIDE_ROSTER"):
        er_core.decompose({1: 1.0}, {1: 1.0}, set(), {1})


def test_build_vintages_columns_and_duplicates():
    rows = [(2000, 1, 7, 100.0, 101.0, 102.0), (2000, 1, 8, 100.0, None, 102.0)]
    v = er_core.build_vintages(rows)[er_core.qindex(2000, 1)]
    assert v["roster"] == {7, 8} and set(v["early"]) == {7} and set(v["late"]) == {7}
    assert v["early"][7] == pytest.approx(100 * ((102 / 101) ** 4 - 1))
    assert v["late"][7] == pytest.approx(100 * ((101 / 100) ** 4 - 1))
    with pytest.raises(ValueError, match="DUPLICATE"):
        er_core.build_vintages(rows + [(2000, 1, 7, 1.0, 1.0, 1.0)])


def test_revision_profile_bands():
    early = {i: 2.0 for i in range(10)}
    rev = {0: 0.0, 1: 0.04, 2: -0.04, 3: 0.05, 4: -0.05, 5: 1.0, 6: -2.0, 7: 0.3, 8: 0.1, 9: -0.1}
    p = er_core.revision_profile(rev, early)
    assert p["shareUp"] == 0.4 and p["shareDown"] == 0.3 and p["shareUnchanged"] == pytest.approx(0.3)
    assert p["shareExactZero"] == 0.1 and p["shareLarge"] == 0.2
    assert p["diffusion"] == pytest.approx(0.1)
    assert p["top20Share"] == pytest.approx(3.0 / sum(abs(x) for x in rev.values()))


def test_block_indices_are_contiguous_blocks():
    idx = er_core.block_indices(134, 4, 50, 1)
    assert idx.shape == (50, 134) and idx.min() >= 0 and idx.max() <= 133
    for row in idx:
        for b in range(0, 132, 4):
            assert list(np.diff(row[b:b + 4])) == [1, 1, 1]
    assert np.array_equal(idx, er_core.block_indices(134, 4, 50, 1))


def test_variance_shares_sum_to_one():
    rng = np.random.default_rng(3)
    terms = {k: rng.normal(size=80) for k in er_core.TERMS}
    total = sum(terms.values())
    shares = er_core.variance_shares(total, terms)
    assert sum(shares.values()) == pytest.approx(1.0)


def test_effective_n_and_twoway_cluster():
    x = np.arange(100, dtype=float)
    assert er_core.effective_n(x) < 5
    rng = np.random.default_rng(5)
    white = rng.normal(size=400)
    assert 250 < er_core.effective_n(white) <= 400
    xs = rng.normal(size=300)
    ys = 0.5 * xs + rng.normal(size=300)
    g1 = np.arange(300) % 30
    g2 = np.arange(300) // 10
    se = er_core.twoway_cluster_se(xs, ys, g1, g2)
    assert math.isfinite(se) and se > 0
    assert er_core.within_slope(xs, ys) == pytest.approx(0.5, abs=0.15)


def test_spearman_and_eta():
    assert er_core.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert er_core.spearman([1, 2, 2, 4], [4, 3, 3, 1]) == pytest.approx(-1.0)
    assert er_core.eta_squared([1, 1, 5, 5], ["a", "a", "b", "b"]) == pytest.approx(1.0)
    assert er_core.between_share([np.array([1.0, 1.0]), np.array([5.0, 5.0])]) == pytest.approx(1.0)


def _synthetic_vintages(seed=11):
    rng = np.random.default_rng(seed)
    rows = []
    for v in range(er_core.TARGET_START - 3, er_core.TARGET_STOP - 2):
        year, q = divmod(v, 4)
        for ident in rng.choice(70, 40, replace=False):
            lv = 100.0 * np.exp(np.cumsum(rng.normal(0.005, 0.002, 3)))
            r3, r4, r5 = (float(x) for x in lv)
            if rng.random() < 0.03:
                r5 = None
            rows.append((year, q + 1, int(ident), r3, r4, r5))
    return er_core.build_vintages(rows)


def test_runner_analysis_on_synthetic_panel(monkeypatch):
    from research.narrative_intelligence.expectation_revision import run_er_g1 as R
    monkeypatch.setattr(R, "REPS", 200)
    monkeypatch.setattr(R, "PERMS", 50)
    vint = _synthetic_vintages()
    recs = R.target_records(vint, {}, {})
    assert len(recs) == 134
    for r in recs:
        r["_early"] = vint[r["T"] - 3]["early"]
        assert r["decomp"]["exactIdentity"]
    rows = R.pooled_rows(recs)
    assert len(rows) == sum(r["decomp"]["n"]["C"] for r in recs)
    ks = R.key_stats(recs, 4)
    assert ks["targets"] == 134
    lo, hi = ks["Q1_medianAbsComposition"]["ci95"]
    assert lo <= ks["Q1_medianAbsComposition"]["estimate"] <= hi
    het = R.id_heterogeneity(rows, lambda x: abs(x[3]), 1)
    assert 0 <= het["etaSquared"] <= 1 and 0 < het["pPermutation"] <= 1
    per = R.individual_persistence(rows, 2, 2)
    assert per["pairs"] > 0 and -1 <= per["corr"] <= 1
    conv = R.convergence(rows, len(recs), 4)
    assert conv["rows"] == len(rows) and conv["twoWayClusterSe"] > 0


def test_frozen_protocol_bytes_unchanged():
    from hashlib import sha256
    digest = sha256(er_core.PROTOCOL.read_bytes()).hexdigest()
    assert digest == "c1e60bb3e5591a0ec8507c2b2523abf159a17fdb5eb9616b018bbde06ec57ebc"


def test_committed_results_match_protocol_and_rule():
    path = er_core.HERE / "results" / "er_g1_results.json"
    res = json.loads(path.read_text(encoding="utf-8"))
    assert res["protocolSha256"] == "c1e60bb3e5591a0ec8507c2b2523abf159a17fdb5eb9616b018bbde06ec57ebc"
    assert res["readCounters"] == {"realizationValues": 0, "marketValues": 0, "officialMedianValues": 0}
    assert res["integrity"]["eligibleTargets"] == 134 and not res["integrity"]["exactIdentityFailures"]
    q1 = res["decision"]["Q1"]
    expected = ("KEEP" if q1["estimate"] >= 0.25 and q1["ci95"][0] > 0.10 and res["decision"]["lower95Block8"] > 0.10
                and res["decision"]["lower95ShutdownExcluded"] > 0.10 else "STOP" if q1["ci95"][1] < 0.25 else "INCONCLUSIVE")
    assert res["decision"]["verdict"] == expected
