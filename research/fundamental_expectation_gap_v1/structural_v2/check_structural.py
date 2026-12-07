"""Focused tests for structural-v2. Not collected by the repository's default `pytest -q` (file name is not test_*.py);
run explicitly:

  python -m pytest -q research/fundamental_expectation_gap_v1/structural_v2/check_structural.py

They test the new valuation code itself (bridges, durations, break-evens, backlog conversion, holding returns,
underweight accounting, total-return index, source pinning), not the repository's existing suite.
"""
import hashlib
import json
import math
import subprocess
from pathlib import Path

import pytest

import structural as S

HERE = Path(__file__).resolve().parent


def explicit_two_stage(f_high, T, f_norm, r, g):
    flows = [f_high] * T
    tv = f_norm / (r - g)
    return S.pv(flows, tv, r) if T else tv


# ---------------------------------------------------------------- duration (GPT item 1)
@pytest.mark.parametrize("f_high,f_norm", [(10.0, 4.0), (10.0, 6.0)])
def test_breakeven_duration_reproduces_target_value(f_high, f_norm):
    r, g = 0.10, 0.03
    target = explicit_two_stage(f_high, 3, f_norm, r, g)
    out = S.breakeven_duration(target, f_high, f_norm, r, g)
    assert out["status"] == "SOLVED"
    assert out["years"] == pytest.approx(3.0, abs=1e-9)


def test_monotonicity_uses_discounted_tail_not_flow_level():
    # f_high >= f_norm (v1's test passes) but f_high < r*TV: value FALLS with duration.
    r, g, f_high, f_norm = 0.10, 0.03, 10.0, 8.0
    assert f_high >= f_norm and f_high < r * f_norm / (r - g)
    v = [explicit_two_stage(f_high, T, f_norm, r, g) for T in range(0, 6)]
    assert all(b < a for a, b in zip(v, v[1:]))
    out = S.breakeven_duration(v[2], f_high, f_norm, r, g)
    assert out["increasingInT"] is False and out["years"] == pytest.approx(2.0, abs=1e-9)


def test_multiple_is_not_duration():
    # EV / run-rate FCFF of 4.0x at r=10%, g=3% with a lower normal flow gives a duration that is not 4 years.
    f_high, f_norm, r, g = 100.0, 20.0, 0.10, 0.03
    ev = 4.0 * f_high
    out = S.breakeven_duration(ev, f_high, f_norm, r, g)
    assert out["status"] == "SOLVED" and abs(out["years"] - 4.0) > 0.5


def test_time_zero_margin_uses_stated_revenue_level():
    ev, rev, k, r, g = 500.0, 100.0, 0.1, 0.10, 0.03
    m = S.required_margin_immediate(ev, rev, k, r, g)
    assert S.fcff(rev, m, k) / (r - g) == pytest.approx(ev)
    # doubling the stated revenue level must lower the required margin: no future revenue is smuggled in
    assert S.required_margin_immediate(ev, 2 * rev, k, r, g) < m


# ---------------------------------------------------------------- SK hynix mechanics
def test_hynix_normal_margin_formula_and_first_normal_flow():
    R0, m0, h, d, k, g = 100.0, 0.8, 0.0, 0.5, 0.1, 0.03
    fl, mn = S.hynix_flows(R0, m0, 0, h, d, k, g)
    assert mn == pytest.approx(1 - 0.2 / 0.5)
    assert fl[0] == pytest.approx(S.fcff(R0 * (1 - d), mn, k))   # T=0: time-zero revenue x (1-d), not a scenario-year revenue
    assert fl[1] == pytest.approx(S.fcff(R0 * (1 - d) * (1 + g), mn, k))


def test_hynix_breakeven_price_decline_hits_target_and_value_falls_with_d():
    R0, m0, k, r, g = 400.0, 0.8, 0.12, 0.10, 0.03
    vals = [S.hynix_ev(R0, m0, 2, 0.05, d, k, r, g) for d in (0.2, 0.4, 0.6)]
    assert vals[0] > vals[1] > vals[2]
    out = S.hynix_breakeven_d(vals[1], R0, m0, 2, 0.05, k, r, g)
    assert out["status"] == "SOLVED" and out["d"] == pytest.approx(0.4, abs=1e-6)
    assert out["m_n"] == pytest.approx(1 - 0.2 / 0.6, abs=1e-6)


def test_hynix_fractional_duration_is_between_neighbours():
    a = S.hynix_ev(400, 0.8, 1, 0.05, 0.5, 0.12, 0.10, 0.03)
    b = S.hynix_ev(400, 0.8, 2, 0.05, 0.5, 0.12, 0.10, 0.03)
    c = S.hynix_ev(400, 0.8, 1.5, 0.05, 0.5, 0.12, 0.10, 0.03)
    assert min(a, b) <= c <= max(a, b)


# ---------------------------------------------------------------- Samsung Heavy mechanics
def test_backlog_converts_exactly_once():
    R0, B, mb = 10.0, 35.0, 0.1
    fl, mn, rows = S.shi_flows(R0, B, mb, 1.0, 0.0, 0.0, 0.0, 0.03)
    assert mn == pytest.approx(mb)                     # p = c = 0 keeps the backlog margin
    op_backlog = sum(min(R0, max(0.0, B - R0 * (t - 1))) * mb for t in range(1, 5))
    assert sum(x["op"] for x in rows[:4]) == pytest.approx(op_backlog + (4 * R0 - B) * mn)
    assert rows[4]["rev"] == pytest.approx(R0)


def test_shi_value_rises_with_new_order_price_and_falls_with_cost():
    base = S.shi_ev(10.0, 35.0, 0.1, 1.0, 0.0, 0.0, 0.02, 0.10, 0.03)
    assert S.shi_ev(10.0, 35.0, 0.1, 1.0, 0.05, 0.0, 0.02, 0.10, 0.03) > base
    assert S.shi_ev(10.0, 35.0, 0.1, 1.0, 0.0, 0.05, 0.02, 0.10, 0.03) < base


# ---------------------------------------------------------------- returns and portfolio accounting (GPT items 5, 7)
def test_holding_return_equals_discount_rate_when_no_interim_cash():
    r = 0.10
    flows, tv = [0.0, 0.0, 0.0], 100.0
    eq0 = S.pv(flows, tv, r)
    out = S.holding_return(flows, tv, r, 0.0, eq0, 3)
    assert out["annualised"] == pytest.approx(r)


def test_holding_return_floor_is_total_loss():
    out = S.holding_return([-50.0], 0.0, 0.10, 0.0, 10.0, 1)
    assert out["annualised"] == -1.0


def test_underweight_accounting_is_explicit():
    assert S.underweight_excess(0.2, 1.0, 0.3, 0.1, 0.002) == 0.0          # no change, no trade, no cost
    x = S.underweight_excess(0.2, 0.5, -0.10, 0.05, 0.0)
    assert x == pytest.approx(0.1 * 0.15)                                    # 10% of capital moved, earns the spread
    assert S.underweight_excess(0.2, 0.5, -0.10, 0.05, 0.002) == pytest.approx(x - 0.002 * 2 * 0.1)


def test_total_return_index_reinvests_on_ex_date():
    lv = {"2026-01-02": 100.0, "2026-01-05": 100.0, "2026-01-06": 98.0, "2026-01-07": 98.0}
    idx, n = S.total_return_index(lv, {"2026-01-07": 2.0})   # record 01-07 -> ex-date 01-06
    assert n == 1
    assert idx["2026-01-06"] == pytest.approx(1.0) and idx["2026-01-07"] == pytest.approx(1.0)


# ---------------------------------------------------------------- preservation and pinning (GPT item 4)
def test_v1_files_unchanged():
    v1 = HERE.parent
    assert hashlib.sha256((v1 / "results" / "result.json").read_bytes()).hexdigest().startswith("24864d7a")
    assert json.loads((v1 / "protocol.json").read_text())["studyId"] == "fundamental-expectation-gap-v1"


def _pinned_commit_available():
    r = subprocess.run(["git", "-C", str(S.ROOT), "cat-file", "-e", S.PIN + "^{commit}"], capture_output=True)
    return r.returncode == 0


@pytest.mark.skipif(not _pinned_commit_available(), reason="pinned signal-history commit not fetched in this checkout")
def test_unregistered_path_is_refused():
    with pytest.raises(SystemExit, match="SOURCE_BLOB_MOVED"):
        S.blob("ledger/benchmarks/SPY.jsonl.gz")


@pytest.mark.skipif(not _pinned_commit_available(), reason="pinned signal-history commit not fetched in this checkout")
def test_result_reproduces_from_pinned_source(tmp_path):
    out = tmp_path / "r.json"
    S.main(out, None)
    new, old = json.loads(out.read_text()), json.loads((HERE / "results" / "structural-result.json").read_text())
    old.pop("kodex200"), new.pop("kodex200")              # issuer files are not redistributed
    assert new == old


def test_registered_scope_and_no_class_fields():
    res = json.loads((HERE / "results" / "structural-result.json").read_text())
    assert set(res["firms"]) == {"000660.KS", "010140.KS"}
    text = json.dumps(res["firms"])
    for forbidden in ('"weight"', '"position"', '"classMEEF"', '"registeredClass"'):
        assert forbidden not in text
    assert math.isfinite(res["firms"]["000660.KS"]["bridge"]["ev"])


# ---------------------------------------------------------------- Mission 09 post-registration comparison
def test_mission09_registered_backlog_row_reproduces_structural_result(tmp_path):
    import mission09_comparison as M
    doc = M.main(tmp_path / "m9.json")
    res = json.loads((HERE / "results" / "structural-result.json").read_text())
    reg_row = doc["samsungHeavy"]["backlog"]["registered_endJune_usd35.9_x1345"]
    assert reg_row["requiredNormalMargin_Rn1_g3"]["r10"] == pytest.approx(
        res["firms"]["010140.KS"]["requiredNormalMargin"]["r10_g3"]["R1.0"], abs=1e-9)
    assert doc["label"] == "POST_REGISTRATION_INPUT_COMPARISON"
    committed = json.loads((HERE / "results" / "mission09-comparison.json").read_text())
    assert json.loads((tmp_path / "m9.json").read_text()) == committed


def test_mission09_comparison_does_not_touch_registered_files():
    import mission09_comparison as M
    before = {p: hashlib.sha256((HERE / p).read_bytes()).hexdigest() for p in ("registration.json", "results/structural-result.json")}
    M.main(HERE / ".m9_tmp.json")
    (HERE / ".m9_tmp.json").unlink()
    after = {p: hashlib.sha256((HERE / p).read_bytes()).hexdigest() for p in before}
    assert before == after
