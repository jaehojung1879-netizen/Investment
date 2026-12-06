import base64
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1] / "research" / "iar_etf_v1"
sys.path.insert(0, str(ROOT))
import iar_etf_v1 as m  # noqa: E402

SPEC_PATH = ROOT / "prereg" / "iar-etf-v1.json"
SPEC = json.loads(SPEC_PATH.read_text())
KR = ["161510", "279530", "069500"]
US = ["MTUM", "SPMO", "XMMO", "SPY", "IWB", "QQQ", "MDY"]
PAIRS = {"161510": "069500", "279530": "069500", "MTUM": "SPY", "SPMO": "SPY", "XMMO": "SPY",
         "XMMO/MDY": "MDY", "MTUM/IWB": "IWB", "MTUM/QQQ": "QQQ", "SPMO/QQQ": "QQQ", "XMMO/QQQ": "QQQ"}


def sessions(n_months, start=(2015, 1)):
    y, mo = start
    out = []
    for _ in range(n_months):
        a = np.datetime64(f"{y:04d}-{mo:02d}")
        days = np.arange(a, a + np.timedelta64(1, "M"), dtype="datetime64[D]")
        out += [str(d) for d in days if np.is_busday(d)]
        mo += 1
        if mo == 13:
            y, mo = y + 1, 1
    return out


def write_fund(prep, sym, days, rets, price=True, cash=0.0, drop=()):
    nav = 100 * np.exp(np.concatenate([[0], np.cumsum(rets)]))
    (prep / f"{sym}-levels.csv").write_text("session,nav_ex_cash,market_close\n" + "".join(
        f"{d},{nav[i]},{nav[i] * 1.0005 if price else ''}\n" for i, d in enumerate(days) if d not in drop))
    (prep / f"{sym}-cash.csv").write_text("ex_date,record_date,pay_date,gross_cash_per_share\n" + "".join(
        f"{days[i]},{days[i]},{days[i]},{cash}\n" for i in range(63, len(days), 63) if cash and days[i] not in drop))


def manifest_for(prep, n, skip=()):
    """ACTUAL manifest shape: top-level cutoff AND coverage.complete_month_cutoff; receipt numbers computed
    independently of the runner (business-day arithmetic)."""
    funds = {p.name.split("-")[0]: {"levels_sha256": m.sha256(p), "cash_sha256": m.sha256(prep / p.name.replace("levels", "cash"))}
             for p in prep.glob("*-levels.csv")}
    ms = sessions(n)
    last_by = {}
    for d in ms:
        last_by[d[:7]] = d
    keys = sorted(last_by)
    pairs = {k: {"benchmark": v, "nav_cash": {"first_month_end": last_by[keys[0]], "last_month_end": last_by[keys[-1]],
                                              "return_month_slots": n - 1}} for k, v in PAIRS.items()}
    fam = {r: {"first_month_end": last_by[keys[0]], "last_month_end": last_by[keys[-1]], "return_month_slots": n - 1} for r in ("KR", "US")}
    man = {"cutoff": "2099-12-31",
           "coverage": {"funds": funds, "pairs": pairs, "family_common_nav_cash": fam, "complete_month_cutoff": "2099-12-31"},
           "products": {"XMMO": {"methodSegments": [{"from": "2019-06-24", "change": "x"}]}}}
    (prep / "manifest.json").write_text(json.dumps(man))
    return man


def world(tmp, drift=0.0, n=96, seed=1, skip=(), price_ids=("161510", "279530", "069500"), cash=0.1):
    rng = np.random.default_rng(seed)
    days = sessions(n)
    bm = rng.normal(0.0003, 0.01, len(days) - 1)
    for i in KR + US:
        if i in skip:
            continue
        base = bm if i in ("069500", "SPY") else bm + (drift if i in ("161510", "279530", "MTUM", "SPMO", "XMMO") else 0.0) + rng.normal(0, 0.002, len(days) - 1)
        write_fund(tmp, i, days, base, price=i in price_ids, cash=cash)
    return manifest_for(tmp, n)


def run_(tmp, man=None):
    return m.run(SPEC, tmp, man or json.loads((tmp / "manifest.json").read_text()))


def test_nw_matches_iid_se_when_no_autocorr():
    x = np.random.default_rng(0).normal(0.01, 0.05, 2000)
    assert abs(m.nw_mean(x)["se"] - x.std() / math.sqrt(2000)) / m.nw_mean(x)["se"] < 0.15


def test_holm_keeps_registered_denominator_with_unmeasured_as_p1():
    st = {}
    h = m.holm({"a": 0.01, "b": None, "c": 0.5}, st)
    assert h["a"] == pytest.approx(0.03) and h["c"] == pytest.approx(1.0) and st == {"b": "UNMEASURED_P1"}


def test_actual_manifest_shape_runs_and_keeps_first_return_month(tmp_path):
    world(tmp_path)
    res = run_(tmp_path)
    for r, ids in (("KR", ["161510", "279530"]), ("US", ["MTUM", "SPMO", "XMMO"])):
        for i in ids:
            d = res["regions"][r]["etfs"][i]
            assert d["full"]["months"] == 95 and d["common"]["months"] == 95  # not 94: first eligible return is kept
    bad = json.loads((tmp_path / "manifest.json").read_text())
    bad["coverage"]["complete_month_cutoff"] = "2098-01-01"
    with pytest.raises(ValueError, match="CUTOFF_FIELDS_DISAGREE"):
        m.run(SPEC, tmp_path, bad)
    del bad["cutoff"]
    assert m.preflight(SPEC, tmp_path, bad)["ok"] is False


def test_holm_inputs_are_the_net_of_base_cost_p_values_not_precost(tmp_path):
    world(tmp_path, drift=0.0001, n=120)
    res = run_(tmp_path)
    assert res["primaryInferenceScenario"] == "bps5_divtax0.0"
    d = res["regions"]["US"]["etfs"]["MTUM"]
    p5, p0 = (d["common"]["scenarios"][k]["pOneSidedPos"] for k in ("bps5_divtax0.0", "bps0_divtax0.0"))
    assert p5 > p0  # cost lowers the mean, so the net p is the larger one
    assert d["holmCommon"] >= min(1.0, p5) - 1e-12


def test_preflight_ok_and_computes_no_return(tmp_path, monkeypatch):
    man = world(tmp_path)
    for name in ("attach_tr", "pair_rows", "evaluate_rows", "run"):
        monkeypatch.setattr(m, name, lambda *a, **k: (_ for _ in ()).throw(AssertionError("return computed in preflight")))
    rep = m.preflight(SPEC, tmp_path, man)
    assert rep["ok"], rep["problems"]
    assert set(rep["funds"]) == set(KR + US) and "numpy" in rep["runtime"]
    assert "maxAbsDailyLogNavChange" not in json.dumps(rep)
    assert "inputDiagnosticsPostLockNoThreshold" not in json.dumps(rep)


def test_preflight_catches_receipt_count_and_hash_problems(tmp_path):
    man = world(tmp_path)
    man["coverage"]["pairs"]["MTUM"]["nav_cash"]["return_month_slots"] = 94
    man["coverage"]["family_common_nav_cash"]["KR"]["return_month_slots"] = 108
    rep = m.preflight(SPEC, tmp_path, man)
    assert not rep["ok"] and any("MTUM:SCHEDULE" in p for p in rep["problems"]) and any("FAMILY_COMMON" in p for p in rep["problems"])
    p = tmp_path / "SPMO-levels.csv"
    p.write_text(p.read_text() + "2099-01-01,1,1\n")
    assert any("SPMO:SHA256_MISMATCH" in x for x in m.preflight(SPEC, tmp_path, man)["problems"])


def test_one_missing_etf_keeps_registered_family_and_other_etfs(tmp_path):
    world(tmp_path, skip=("XMMO",))
    us = run_(tmp_path)["regions"]["US"]
    assert us["etfs"]["XMMO"]["verdict"] == "SOURCE_BLOCKED"
    assert us["etfs"]["MTUM"]["verdict"] in ("KEEP_FOR_PROSPECTIVE", "INCONCLUSIVE", "REJECT")
    assert us["familySizeHolm"] == 3 and us["familySizeDesigned"] == 3
    sc = us["etfs"]["MTUM"]["full"]["scenarios"]
    assert us["etfs"]["MTUM"]["holmFull"] >= min(1.0, sc["bps5_divtax0.0"]["pOneSidedPos"]) - 1e-12


def test_session_mismatch_gap_is_refused_not_compressed(tmp_path):
    world(tmp_path)
    days = sessions(96)
    last = {}
    for d in days:
        last[d[:7]] = d
    write_fund(tmp_path, "MTUM", days, np.random.default_rng(5).normal(0.0003, 0.01, len(days) - 1), drop=(last["2018-03"],))
    man = manifest_for(tmp_path, 96)
    d = run_(tmp_path, man)["regions"]["US"]["etfs"]["MTUM"]
    assert d["evidence"]["sessionMismatchMonths"] >= 1
    assert d["full"]["status"] == "NONCONTIGUOUS_REFUSED" and d["verdict"] == "SOURCE_BLOCKED"


def test_us_nav_only_kr_price_path_and_controls(tmp_path):
    world(tmp_path)
    res = run_(tmp_path)["regions"]
    mt = res["US"]["etfs"]["MTUM"]
    assert mt["evidence"]["marketPricePath"] is False and "marketPricePath" not in mt
    assert set(mt["secondaryControls"]) == {"IWB", "QQQ"}
    assert set(res["US"]["etfs"]["XMMO"]["secondaryControls"]) == {"MDY", "QQQ"}
    assert res["US"]["etfs"]["XMMO"]["secondaryControls"]["MDY"]["result"]["status"] == "COMPUTED"
    assert res["KR"]["etfs"]["161510"]["evidence"]["marketPricePath"] is True
    assert "navMinusPriceMeanLogRel" in res["KR"]["etfs"]["161510"]


def test_absolute_stats_horizons_and_gross_path_statistics(tmp_path):
    world(tmp_path, drift=0.0003, n=130)
    f = run_(tmp_path)["regions"]["US"]["etfs"]["SPMO"]["full"]
    assert {"cagr", "annualVol", "absoluteMDD", "sharpe"} <= set(f["etfAbsolute"])
    assert f["etfAbsolute"]["sharpe"].startswith("UNAVAILABLE")
    for h in ("6", "12", "24", "36", "48", "60"):
        w = f["horizons"][h]
        assert w["costAdjWinRate"] <= w["grossWinRate"] and w["nonOverlappingN"] >= 1
    s0, s50 = f["scenarios"]["bps0_divtax0.0"], f["scenarios"]["bps50_divtax0.0"]
    assert s0["relativeMDDGross"] == s50["relativeMDDGross"] and s50["mean"] < s0["mean"]


def test_terminal_tax_is_applied_to_each_paths_own_gain():
    e, b = np.full(12, 0.02), np.full(12, 0.01)
    t = m.terminal_tax_paths(e, b, [0.0, 0.22])
    we, wb = math.exp(0.24), math.exp(0.12)
    assert t["0.0"]["logRatio"] == pytest.approx(0.12)
    assert t["0.22"]["etfAfterTaxWealth"] == pytest.approx(we - 0.22 * (we - 1))
    assert t["0.22"]["benchmarkAfterTaxWealth"] == pytest.approx(wb - 0.22 * (wb - 1))


def test_method_segments_cross_months_excluded_and_short_segments_reported(tmp_path):
    world(tmp_path, n=120)
    d = run_(tmp_path)["regions"]["US"]["etfs"]["XMMO"]
    assert d["evidence"]["methodCrossingMonthsExcluded"] == 1
    assert len(d["methodSegments"]) == 2 and d["currentMethod"]["months"] < d["full"]["months"]
    assert any(s["result"].get("status") == "COMPUTED" for s in d["methodSegments"])


def test_planted_edge_keep_and_planted_loss_reject(tmp_path):
    world(tmp_path, drift=0.0004, n=160)
    r = run_(tmp_path)["regions"]["US"]["etfs"]["MTUM"]
    assert r["verdict"] == "KEEP_FOR_PROSPECTIVE" and r["evidenceTier"] == "STATISTICALLY_SUPPORTED"
    world(tmp_path, drift=-0.0004, n=160)
    assert run_(tmp_path)["regions"]["US"]["etfs"]["MTUM"]["verdict"] == "REJECT"


def test_short_history_reported_descriptively_but_not_inference_eligible(tmp_path):
    world(tmp_path, n=20)
    d = run_(tmp_path)["regions"]["KR"]["etfs"]["161510"]
    assert d["full"]["status"] == "COMPUTED" and d["full"]["inferenceEligible"] is False
    assert d["verdict"] == "INCONCLUSIVE"


# ---- gate, approval commit, lock -------------------------------------------------------------
def gate_env(tmp_path, monkeypatch, committed=None, lock_exists=False, preflight_break=False):
    man = world(tmp_path)
    if preflight_break:
        man["coverage"]["pairs"]["SPMO"]["nav_cash"]["return_month_slots"] = 1
        (tmp_path / "manifest.json").write_text(json.dumps(man))
    root = tmp_path / "root"
    for f in m.CODE_FILES:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("code")
    ap = root / m.APPROVAL_PATH
    ap.parent.mkdir(parents=True, exist_ok=True)
    ap.write_text(json.dumps({"studyId": "iar-etf-v1", "specSha256": m.sha256(SPEC_PATH), "sourceManifestSha256": m.sha256(tmp_path / "manifest.json"),
                              "codeSha256": {f: m.sha256(root / f) for f in m.CODE_FILES}, "runtime": m.runtime_info(), "reviewedSha": "r" * 40}))
    calls = []

    def api(method, path, fields=None):
        calls.append((method, path))
        if "matching-refs" in path:
            return [{"ref": "x"}] if lock_exists else []
        if "/contents/" in path:
            return {"content": base64.b64encode(ap.read_bytes() if committed is None else committed).decode()}
        if "/commits/" in path:
            return {"author": {"login": "jaehojung1879-netizen"}, "commit": {"verification": {"verified": True}},
                    "parents": [{"sha": "r" * 40}], "files": [{"filename": m.APPROVAL_PATH}]}
        return {}
    monkeypatch.setattr(m, "head_sha", lambda r: "a" * 40)
    monkeypatch.setattr(m, "gh_api", api)
    args = ["--spec", str(SPEC_PATH), "--source-manifest", str(tmp_path / "manifest.json"), "--prepared-dir", str(tmp_path),
            "--execute", "--approval", str(ap), "--out", str(tmp_path / "o.json"), "--root", str(root)]
    return args, calls, root


def test_cli_without_execute_computes_nothing(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "iar_etf_v1.py"), "--spec", str(SPEC_PATH), "--source-manifest", "x", "--prepared-dir", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and "REFUSED" in (r.stderr + r.stdout)


def test_full_gated_run_creates_exactly_one_lock_and_is_one_shot(tmp_path, monkeypatch):
    args, calls, root = gate_env(tmp_path, monkeypatch)
    m.main(args)
    assert (tmp_path / "o.json").exists()
    assert [c for c in calls if c[0] == "POST"] == [("POST", f"repos/{m.REPO}/git/refs")]
    with pytest.raises(SystemExit, match="RESULT_ALREADY_EXISTS"):
        m.main(args)


def test_approval_file_must_be_at_fixed_path_and_match_pins(tmp_path, monkeypatch):
    args, calls, root = gate_env(tmp_path, monkeypatch)
    other = tmp_path / "other.json"
    other.write_text((root / m.APPROVAL_PATH).read_text())
    a2 = list(args)
    a2[a2.index("--approval") + 1] = str(other)
    with pytest.raises(SystemExit, match="APPROVAL_FILE_NOT_AT_FIXED_PATH"):
        m.main(a2)
    (root / m.CODE_FILES[1]).write_text("changed")
    with pytest.raises(SystemExit, match="APPROVAL_DOES_NOT_MATCH_CODE"):
        m.main(args)
    assert not [c for c in calls if c[0] == "POST"]


def test_runtime_pin_enforced(tmp_path, monkeypatch):
    args, calls, root = gate_env(tmp_path, monkeypatch)
    ap = root / m.APPROVAL_PATH
    d = json.loads(ap.read_text())
    d["runtime"] = {"python": "0.0.0", "numpy": "0.0.0"}
    ap.write_text(json.dumps(d))
    with pytest.raises(SystemExit, match="APPROVAL_DOES_NOT_MATCH_RUNTIME"):
        m.main(args)


def test_committed_bytes_must_equal_read_bytes_before_lock(tmp_path, monkeypatch):
    args, calls, root = gate_env(tmp_path, monkeypatch, committed=b"{}")
    with pytest.raises(SystemExit, match="APPROVAL_BYTES_NOT_THE_COMMITTED_BYTES"):
        m.main(args)
    assert not [c for c in calls if c[0] == "POST"]


def test_preflight_failure_stops_before_lock(tmp_path, monkeypatch):
    args, calls, root = gate_env(tmp_path, monkeypatch, preflight_break=True)
    with pytest.raises(SystemExit, match="PREFLIGHT_FAILED_BEFORE_LOCK"):
        m.main(args)
    assert not [c for c in calls if c[0] == "POST"]


def test_existing_lock_refuses_and_failure_after_lock_is_preserved(tmp_path, monkeypatch):
    args, calls, root = gate_env(tmp_path, monkeypatch, lock_exists=True)
    with pytest.raises(SystemExit, match="LOCK_ALREADY_EXISTS"):
        m.main(args)
    args, calls, root = gate_env(tmp_path, monkeypatch)
    monkeypatch.setattr(m, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        m.main(args)
    assert (tmp_path / "o.failure.json").exists() and [c for c in calls if c[0] == "POST"]


def test_approval_commit_must_be_owner_signed_single_file_child():
    good = {"author": {"login": m.REPO.split("/")[0]}, "commit": {"verification": {"verified": True}}, "parents": [{"sha": "r"}],
            "files": [{"filename": m.APPROVAL_PATH}]}

    def api(c):
        return lambda method, path, fields=None: {"content": base64.b64encode(b"x").decode()} if "/contents/" in path else c
    m.verify_approval_commit("h", "r", b"x", api(good))
    for bad in ({**good, "author": {"login": "z"}}, {**good, "commit": {"verification": {"verified": False}}},
                {**good, "parents": [{"sha": "q"}]}, {**good, "files": [{"filename": m.APPROVAL_PATH}, {"filename": "x"}]}):
        with pytest.raises(SystemExit, match="APPROVAL_COMMIT_NOT_TRUSTED"):
            m.verify_approval_commit("h", "r", b"x", api(bad))


def test_stage_a_files_are_in_the_tree_byte_identical_to_the_pinned_commit():
    root = ROOT.parents[1]
    for f in m.CODE_FILES[1:]:
        assert (root / f).exists()
    out = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "-q", "2479f86984aa1556e4564cdaababfb86540777e5^{commit}"], capture_output=True, text=True)
    if out.returncode == 0:  # commit reachable in this checkout
        for f in ("research/iar_etf_v1_sources/source-manifest.json", m.CODE_FILES[1]):
            pinned = subprocess.check_output(["git", "-C", str(root), "show", f"2479f86984aa1556e4564cdaababfb86540777e5:{f}"])
            assert (root / f).read_bytes() == pinned
    assert m.sha256(root / "research/iar_etf_v1_sources/source-manifest.json") == "89461214c34de8f7e4cb57f94b7ca22aa9ddfc911b946c07f76e7e8726f946df"
