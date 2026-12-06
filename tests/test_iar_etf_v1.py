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


def write_fund(prep, sym, days, rets, price=True, cash_every=63, cash=0.0, shift=()):
    nav = 100 * np.exp(np.concatenate([[0], np.cumsum(rets)]))
    (prep / f"{sym}-levels.csv").write_text("session,nav_ex_cash,market_close\n" + "".join(
        f"{d},{nav[i]},{nav[i] * 1.0005 if price else ''}\n" for i, d in enumerate(days) if d not in shift))
    (prep / f"{sym}-cash.csv").write_text("ex_date,record_date,pay_date,gross_cash_per_share\n" + "".join(
        f"{days[i]},{days[i]},{days[i]},{cash}\n" for i in range(cash_every, len(days), cash_every) if cash and days[i] not in shift))


def manifest_for(prep, extra=None):
    funds = {p.name.split("-")[0]: {"levels_sha256": m.sha256(p), "cash_sha256": m.sha256(prep / p.name.replace("levels", "cash"))}
             for p in prep.glob("*-levels.csv")}
    man = {"complete_month_cutoff": "2099-12-31", "coverage": {"funds": funds},
           "products": {"XMMO": {"methodSegments": [{"from": "2019-06-24", "change": "x"}]}}}
    man.update(extra or {})
    (prep / "manifest.json").write_text(json.dumps(man))
    return man


def world(tmp, drift_etf=0.0, n=96, seed=1, skip=(), price_ids=("161510", "279530", "069500")):
    rng = np.random.default_rng(seed)
    days = sessions(n)
    bm = rng.normal(0.0003, 0.01, len(days) - 1)
    for ids in (["161510", "279530", "069500"], ["MTUM", "SPMO", "XMMO", "SPY"]):
        for i in ids:
            if i in skip:
                continue
            base = bm if i in ("069500", "SPY") else bm + drift_etf + rng.normal(0, 0.002, len(days) - 1)
            write_fund(tmp, i, days, base, price=i in price_ids, cash=0.1)
    return manifest_for(tmp)


def test_nw_matches_iid_se_when_no_autocorr():
    x = np.random.default_rng(0).normal(0.01, 0.05, 2000)
    s = m.nw_mean(x)
    assert abs(s["se"] - x.std() / math.sqrt(len(x))) / s["se"] < 0.15


def test_holm_monotone_and_none():
    h = m.holm({"a": 0.01, "b": 0.04, "c": None})
    assert h["a"] == pytest.approx(0.02) and h["b"] == pytest.approx(0.04) and h["c"] is None


def run_(tmp, man=None):
    return m.run(SPEC, tmp, man or json.loads((tmp / "manifest.json").read_text()))


def test_gate_refuses_without_execute_and_without_matching_approval(tmp_path):
    with pytest.raises(SystemExit):
        m.main(["--spec", str(SPEC_PATH), "--source-manifest", "x", "--prepared-dir", str(tmp_path)])
    world(tmp_path)
    root = ROOT.parents[1]
    code = {f: m.sha256(root / f) for f in m.CODE_FILES if (root / f).exists()}
    if len(code) != len(m.CODE_FILES):  # Stage A script lives on a sibling branch until merged
        code = {f: "x" for f in m.CODE_FILES}
    ap = tmp_path / "ap.json"
    base = {"studyId": "iar-etf-v1", "specSha256": m.sha256(SPEC_PATH), "sourceManifestSha256": m.sha256(tmp_path / "manifest.json"), "codeSha256": code}
    ap.write_text(json.dumps({**base, "sourceManifestSha256": "bad"}))
    args = ["--spec", str(SPEC_PATH), "--source-manifest", str(tmp_path / "manifest.json"), "--prepared-dir", str(tmp_path), "--execute", "--approval", str(ap), "--out", str(tmp_path / "o.json"), "--root", str(root)]
    with pytest.raises(SystemExit, match="APPROVAL_DOES_NOT_MATCH"):
        m.main(args)
    assert not (tmp_path / "o.json").exists()


def test_gate_passes_with_matching_hashes_once(tmp_path, monkeypatch):
    world(tmp_path)
    root = tmp_path / "root"
    for f in m.CODE_FILES:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("code")
    ap = tmp_path / "ap.json"
    ap.write_text(json.dumps({"studyId": "iar-etf-v1", "specSha256": m.sha256(SPEC_PATH), "sourceManifestSha256": m.sha256(tmp_path / "manifest.json"),
                              "codeSha256": {f: m.sha256(root / f) for f in m.CODE_FILES}}))
    d = json.loads(ap.read_text())
    d["reviewedSha"] = "r" * 40
    ap.write_text(json.dumps(d))
    calls = []
    monkeypatch.setattr(m, "head_sha", lambda r: "a" * 40)
    monkeypatch.setattr(m, "gh_api", lambda method, path, fields=None: calls.append((method, path)) or ([] if method == "GET" and "matching-refs" in path else {
        "author": {"login": "o"}, "commit": {"verification": {"verified": True}}, "parents": [{"sha": "r" * 40}], "files": [{"filename": m.APPROVAL_PATH}]}))
    args = ["--spec", str(SPEC_PATH), "--source-manifest", str(tmp_path / "manifest.json"), "--prepared-dir", str(tmp_path), "--execute", "--approval", str(ap), "--out", str(tmp_path / "o.json"), "--root", str(root), "--repo", "o/x"]
    m.main(args)
    assert (tmp_path / "o.json").exists()
    assert sum(1 for c in calls if c[0] == "POST") == 2 and calls.index(next(c for c in calls if c[0] == "POST")) > 0
    with pytest.raises(SystemExit, match="RESULT_ALREADY_EXISTS"):
        m.main(args)
    (root / m.CODE_FILES[1]).write_text("changed")
    (tmp_path / "o.json").unlink()
    with pytest.raises(SystemExit, match="APPROVAL_DOES_NOT_MATCH_CODE"):
        m.main(args)


def test_one_missing_etf_does_not_block_others(tmp_path):
    world(tmp_path, skip=("XMMO",))
    us = run_(tmp_path)["regions"]["US"]
    assert us["etfs"]["XMMO"]["verdict"] == "SOURCE_BLOCKED"
    assert us["etfs"]["MTUM"]["verdict"] in ("KEEP_FOR_PROSPECTIVE", "INCONCLUSIVE", "REJECT")
    assert us["familySizeDesigned"] == 3 and us["familySizeEvaluated"] == 2


def test_hash_mismatch_blocks_only_that_fund(tmp_path):
    world(tmp_path)
    p = tmp_path / "MTUM-levels.csv"
    p.write_text(p.read_text() + "2099-01-01,1,1\n")
    us = run_(tmp_path, json.loads((tmp_path / "manifest.json").read_text()))["regions"]["US"]
    assert us["etfs"]["MTUM"]["verdict"] == "SOURCE_BLOCKED"
    assert us["etfs"]["SPMO"]["verdict"] != "SOURCE_BLOCKED"


def test_session_mismatch_month_is_excluded_not_redated(tmp_path):
    world(tmp_path)
    days = sessions(96)
    last_of_month = {}
    for d in days:
        last_of_month[d[:7]] = d
    gone = last_of_month["2018-03"]
    rng = np.random.default_rng(5)
    write_fund(tmp_path, "MTUM", days, rng.normal(0.0003, 0.01, len(days) - 1), shift=(gone,))
    man = manifest_for(tmp_path)
    d = run_(tmp_path, man)["regions"]["US"]["etfs"]["MTUM"]
    assert d["evidence"]["sessionMismatchMonths"] >= 1
    assert d["full"]["months"] < 95


def test_us_is_nav_only_and_kr_has_price_path(tmp_path):
    world(tmp_path)
    res = run_(tmp_path)["regions"]
    assert res["US"]["etfs"]["MTUM"]["evidence"]["marketPricePath"] is False
    assert "marketPricePath" not in res["US"]["etfs"]["MTUM"]
    assert res["KR"]["etfs"]["161510"]["evidence"]["marketPricePath"] is True
    assert "navMinusPriceMeanLogRel" in res["KR"]["etfs"]["161510"]


def test_method_boundary_months_excluded_from_current(tmp_path):
    world(tmp_path, n=120)
    d = run_(tmp_path)["regions"]["US"]["etfs"]["XMMO"]
    assert d["evidence"]["methodCrossingMonthsExcludedFromCurrent"] == 1
    assert d["currentMethod"]["months"] < d["full"]["months"]


def test_planted_edge_keep_and_planted_loss_reject(tmp_path):
    world(tmp_path, drift_etf=0.0004, n=160)
    assert run_(tmp_path)["regions"]["US"]["etfs"]["MTUM"]["verdict"] == "KEEP_FOR_PROSPECTIVE"
    world(tmp_path, drift_etf=-0.0004, n=160)
    assert run_(tmp_path)["regions"]["US"]["etfs"]["MTUM"]["verdict"] == "REJECT"


def test_cost_lowers_mean_and_break_even_positive(tmp_path):
    world(tmp_path, drift_etf=0.0003, n=120)
    d = run_(tmp_path)["regions"]["US"]["etfs"]["SPMO"]["full"]
    assert d["scenarios"]["bps50_divtax0.0"]["mean"] < d["scenarios"]["bps0_divtax0.0"]["mean"]
    assert d["breakEvenOneWayBps"] > 0
    assert d["scenarios"]["bps0_divtax0.154"]["mean"] != d["scenarios"]["bps0_divtax0.0"]["mean"]


def test_short_history_is_source_blocked(tmp_path):
    world(tmp_path, n=20)
    assert run_(tmp_path)["regions"]["KR"]["etfs"]["161510"]["verdict"] == "SOURCE_BLOCKED"


def test_cli_without_execute_computes_nothing(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "iar_etf_v1.py"), "--spec", str(SPEC_PATH), "--source-manifest", "x", "--prepared-dir", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and "REFUSED" in (r.stderr + r.stdout)


def test_approval_commit_must_be_owner_signed_single_file_child():
    good = {"author": {"login": "o"}, "commit": {"verification": {"verified": True}}, "parents": [{"sha": "r"}], "files": [{"filename": m.APPROVAL_PATH}]}
    m.verify_approval_commit("o/x", "h", "r", lambda *a: good)
    for bad in ({**good, "author": {"login": "z"}}, {**good, "commit": {"verification": {"verified": False}}},
                {**good, "parents": [{"sha": "q"}]}, {**good, "files": [{"filename": m.APPROVAL_PATH}, {"filename": "x"}]}):
        with pytest.raises(SystemExit, match="APPROVAL_COMMIT_NOT_TRUSTED"):
            m.verify_approval_commit("o/x", "h", "r", lambda *a, b=bad: b)


def test_lock_refuses_any_existing_ref_and_posts_two_tags_otherwise():
    posts = []
    with pytest.raises(SystemExit, match="LOCK_ALREADY_EXISTS"):
        m.acquire_lock("o/x", "h", "s", lambda mth, p, f=None: [{"ref": "r"}])
    m.acquire_lock("o/x", "h", "s", lambda mth, p, f=None: posts.append(f) or ([] if mth == "GET" else {}))
    assert [x["ref"] for x in posts if x] == [m.LOCK_PREFIX, m.LOCK_PREFIX + "-s"]
