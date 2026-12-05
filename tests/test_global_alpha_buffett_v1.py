"""Global Alpha & Buffett Research Program v1: synthetic checks of the statistics, the input guard, the execution gate
and the outcome firewall. No real return series is read by any test."""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import math
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
PROG = ROOT / "research" / "global_alpha_buffett_v1"
sys.path.insert(0, str(PROG / "code"))

import french_monthly as fm  # noqa: E402
import horizon_stats as hs  # noqa: E402


def _iid(n=1200, seed=1):
    rng = np.random.default_rng(seed)
    m = rng.normal(0.007, 0.045, n)
    return 0.9 * m + rng.normal(0.001, 0.02, n), m


def test_annualised_log_excess_is_horizon_invariant_up_to_edges():
    a, m = _iid()
    d = np.log1p(a) - np.log1p(m)
    for h in hs.HORIZONS:
        p = hs.horizon_point(a, m, h)
        inner = d[h - 1: len(d) - h + 1].mean() if h > 1 else d.mean()
        assert abs(p["annualisedLogExcess"] - 12 * d.mean()) < 12 * abs(d.mean() - inner) + 0.02


def test_variance_ratio_near_one_iid_below_one_mean_reverting():
    a, m = _iid(n=6000)
    assert abs(hs.horizon_point(a, m, 12)["varianceRatio"] - 1) < 0.15
    rng = np.random.default_rng(3)
    e = rng.normal(0, 0.02, 6001)
    d = e[1:] - 0.9 * e[:-1]  # MA(1) with negative autocorrelation
    bench = np.zeros(6000)
    leg = np.expm1(d)
    assert hs.horizon_point(leg, bench, 12)["varianceRatio"] < 0.3


def test_win_rate_rises_with_horizon_under_iid_and_matches_implied():
    a, m = _iid(n=20000, seed=7)
    p1, p60 = hs.horizon_point(a, m, 1), hs.horizon_point(a, m, 60)
    assert p60["iidGaussianImpliedWinRate"] > p1["iidGaussianImpliedWinRate"]
    assert abs(p60["winRateMinusImplied"]) < 0.05


def test_single_stock_fixed_hold_never_reported():
    a, m = _iid(n=200)
    keys = set(hs.horizon_point(a, m, 12))
    assert not any("fixedHold" in k or "buyAndHold" in k for k in keys)
    assert hs.horizon_point(a, m, 240)["status"] == "NOT_ESTIMABLE_SAMPLE_SHORTER_THAN_HORIZON"


def test_holm_and_by_known_values():
    h = hs.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": None})
    assert h["a"] == pytest.approx(0.04) and h["c"] == pytest.approx(0.09) and h["b"] == pytest.approx(0.09) and h["d"] == 1.0
    by = hs.benjamini_yekutieli({"a": 0.01, "b": 0.02})
    c = 1 + 1 / 2
    assert by["a"] == pytest.approx(min(by["b"], 0.01 * 2 * c)) and by["b"] == pytest.approx(0.02 * c)


def test_mde_matches_formula():
    z = 1.959964 + 0.841621
    assert hs.mde_annualised(0.10, 13.75) == pytest.approx(z * 0.10 / math.sqrt(13.75), rel=1e-4)


def test_vr_h1_not_tested():
    a, m = _iid(n=300)
    assert hs.iid_null_pvalues(a, m, 1, 20, 1)["varianceRatio"] is None


def _zip(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("X.csv", text)
    return buf.getvalue()


FIXTURE = "note line\n\n  Value Weight Returns -- Monthly\n,Lo 10,Hi 10\n202001,  1.00, 2.00\n202002, -1.00, 3.00\n\n"


def test_french_reader_parses_and_refuses(tmp_path):
    p = tmp_path / "f.zip"
    p.write_bytes(_zip(FIXTURE))
    good = hashlib.sha256(p.read_bytes()).hexdigest()
    t = fm.verified_text(p, good)
    tb = fm.monthly_table(t, "Value Weight Returns -- Monthly", ["Hi 10"])
    assert tb["Hi 10"] == [2.0, 3.0] and tb["__months__"] == ["202001", "202002"]
    with pytest.raises(fm.InputRefused, match="INPUT_HASH_MISMATCH"):
        fm.verified_text(p, "0" * 64)
    with pytest.raises(fm.InputRefused, match="COLUMN_NOT_FOUND"):
        fm.monthly_table(t, "Value Weight Returns -- Monthly", ["Med 40"])
    with pytest.raises(fm.InputRefused, match="MISSING_SENTINEL"):
        fm.monthly_table(FIXTURE.replace(" 3.00", " -99.99"), "Value Weight Returns -- Monthly", ["Hi 10"])
    with pytest.raises(fm.InputRefused, match="NON_CONSECUTIVE"):
        fm.monthly_table(FIXTURE.replace("202002", "202004"), "Value Weight Returns -- Monthly", ["Hi 10"])


def test_execute_refuses_without_authorization(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(PROG / "code" / "run_e1_horizon.py"), "--execute", str(tmp_path / "out"),
                        "--raw", str(tmp_path), "--authorization", str(tmp_path / "none.json")], capture_output=True, text=True)
    assert r.returncode != 0 and "NO_OWNER_AUTHORIZATION" in (r.stderr + r.stdout)
    assert not (tmp_path / "out").exists()


def test_synthetic_run_is_labelled_and_complete(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(PROG / "code" / "run_e1_horizon.py"), "--synthetic", str(tmp_path)],
                       capture_output=True, text=True, check=True)
    res = json.loads((tmp_path / "e1-result.json").read_text())
    assert res["evidenceClass"] == "SYNTHETIC_FIXTURE_NOT_EVIDENCE" and all(k.startswith("SYN_") for k in res["legs"])
    assert r.returncode == 0


def test_no_authorization_or_result_is_committed():
    assert not (PROG / "approval" / "authorization-e1.json").exists()
    assert not (PROG / "results").exists()
    pkt = json.loads((PROG / "approval" / "approval-packet-e1.json").read_text())
    assert pkt["historical_execution_authorized"] is False


def test_approval_packet_digests_match_committed_files():
    pkt = json.loads((PROG / "approval" / "approval-packet-e1.json").read_text())
    assert hashlib.sha256((PROG / pkt["specFile"]).read_bytes()).hexdigest() == pkt["specSha256"]
    for f, h in pkt["codeSha256"].items():
        assert hashlib.sha256((PROG / f).read_bytes()).hexdigest() == h, f
    man = {json.loads(x)["localName"]: json.loads(x)["sha256"] for x in (PROG / "sources" / "source-manifest.jsonl").read_text().splitlines()}
    for i in pkt["inputs"]:
        assert man[i["file"]] == i["sha256"]


OUTCOME_FUNCS = {"horizon_point", "bootstrap_ci", "iid_null_pvalues", "window_sums", "window_products", "variance_ratio", "monthly_table"}


@pytest.mark.parametrize("name", ["inspect_sources.py", "build_eligibility.py", "build_publication_timeline.py",
                                  "build_investment_mapping.py", "build_prereg.py", "fetch_sources.py"])
def test_outcome_free_scripts_call_no_return_function(name):
    tree = ast.parse((PROG / "code" / name).read_text())
    called = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)
              for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert not (called & OUTCOME_FUNCS), called & OUTCOME_FUNCS


def test_mapping_relations_and_atlas_refs():
    rows = list(csv.DictReader((PROG / "mapping" / "investment-external-map.csv").open()))
    allowed = {"EXACT_SAME", "SIMILAR", "PARTIAL_OVERLAP", "NEW_INFORMATION", "DEFINITION_MISMATCH", "NOT_COMPARABLE"}
    assert rows and all(r["relation"] in allowed for r in rows)
    assert all("NOT_IN_REGISTRY" not in r["atlasRegistryCheck"] for r in rows)


def test_no_restricted_raw_data_committed():
    for p in PROG.rglob("*"):
        assert p.suffix.lower() not in {".zip", ".xlsx", ".parquet", ".pdf"}, p
