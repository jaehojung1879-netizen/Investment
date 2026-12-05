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


def months(n, start=(2015, 1)):
    y, mo = start
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{mo:02d}-28")
        mo += 1
        if mo == 13:
            y, mo = y + 1, 1
    return out


def write(path, ms, rets, div=None, operated=None):
    nav = 100 * np.exp(np.concatenate([[0], np.cumsum(rets)]))
    with open(path, "w") as f:
        f.write("month_end,nav_tr,div_yield,operated\n")
        for i, d in enumerate(ms):
            f.write(f"{d},{nav[i]},{'' if div is None else div},{1 if operated is None else operated[i]}\n")


def world(tmp, drift_etf=0.0, n=96, seed=1, skip=()):
    rng = np.random.default_rng(seed)
    ms = months(n)
    bm = rng.normal(0.006, 0.04, n - 1)
    for r, ids in (("KR", ["161510", "279530", "069500"]), ("US", ["MTUM", "SPMO", "XMMO", "SPY"])):
        for i in ids:
            if i in skip:
                continue
            base = bm if i in ("069500", "SPY") else bm + drift_etf + rng.normal(0, 0.01, n - 1)
            write(tmp / f"{i}.csv", ms, base, div=0.003)
    return tmp


def test_nw_matches_iid_se_when_no_autocorr():
    x = np.random.default_rng(0).normal(0.01, 0.05, 2000)
    s = m.nw_mean(x)
    assert abs(s["se"] - x.std() / math.sqrt(len(x))) / s["se"] < 0.15


def test_holm_monotone_and_none():
    h = m.holm({"a": 0.01, "b": 0.04, "c": None})
    assert h["a"] == pytest.approx(0.02) and h["b"] == pytest.approx(0.04) and h["c"] is None


def test_gate_refuses_without_execute_and_approval(tmp_path):
    with pytest.raises(SystemExit):
        m.main(["--spec", str(SPEC_PATH), "--inputs", str(tmp_path)])
    with pytest.raises(SystemExit):
        m.main(["--spec", str(SPEC_PATH), "--inputs", str(tmp_path), "--execute", "--approval", str(tmp_path / "x.json"), "--out", str(tmp_path / "o.json")])


def test_gate_requires_matching_hashes_and_runs(tmp_path):
    world(tmp_path)
    man = {p.stem: {"sha256": m.sha256(p)} for p in tmp_path.glob("*.csv")}
    (tmp_path / "MANIFEST.json").write_text(json.dumps(man))
    ap = tmp_path / "ap.json"
    ap.write_text(json.dumps({"studyId": "iar-etf-v1", "specSha256": "bad", "manifestSha256": m.sha256(tmp_path / "MANIFEST.json")}))
    with pytest.raises(SystemExit):
        m.main(["--spec", str(SPEC_PATH), "--inputs", str(tmp_path), "--execute", "--approval", str(ap), "--out", str(tmp_path / "o.json")])
    ap.write_text(json.dumps({"studyId": "iar-etf-v1", "specSha256": m.sha256(SPEC_PATH), "manifestSha256": m.sha256(tmp_path / "MANIFEST.json")}))
    m.main(["--spec", str(SPEC_PATH), "--inputs", str(tmp_path), "--execute", "--approval", str(ap), "--out", str(tmp_path / "o.json")])
    with pytest.raises(SystemExit):  # result exists: one-shot
        m.main(["--spec", str(SPEC_PATH), "--inputs", str(tmp_path), "--execute", "--approval", str(ap), "--out", str(tmp_path / "o.json")])


def test_one_missing_etf_does_not_block_others(tmp_path):
    world(tmp_path, skip=("XMMO",))
    res = m.run(SPEC, tmp_path, None, False)
    us = res["regions"]["US"]
    assert us["etfs"]["XMMO"]["verdict"] == "SOURCE_BLOCKED"
    assert us["etfs"]["MTUM"]["verdict"] in ("KEEP_FOR_PROSPECTIVE", "INCONCLUSIVE", "REJECT")
    assert us["familySizeDesigned"] == 3 and us["familySizeEvaluated"] == 2


def test_sha_mismatch_blocks_only_that_etf(tmp_path):
    world(tmp_path)
    man = {p.stem: {"sha256": m.sha256(p)} for p in tmp_path.glob("*.csv")}
    man["MTUM"]["sha256"] = "0" * 64
    res = m.run(SPEC, tmp_path, man, True)
    assert res["regions"]["US"]["etfs"]["MTUM"]["verdict"] == "SOURCE_BLOCKED"
    assert res["regions"]["US"]["etfs"]["SPMO"]["verdict"] != "SOURCE_BLOCKED"


def test_non_operated_month_blocks(tmp_path):
    world(tmp_path)
    ms = months(96)
    write(tmp_path / "MTUM.csv", ms, np.zeros(95), operated=[0] + [1] * 95)
    res = m.run(SPEC, tmp_path, None, False)
    assert res["regions"]["US"]["blocked"]["MTUM"] == "NON_OPERATED_MONTH_PRESENT"


def test_planted_edge_keep_and_planted_loss_reject(tmp_path):
    world(tmp_path, drift_etf=0.004, n=160)
    keep = m.run(SPEC, tmp_path, None, False)["regions"]["US"]["etfs"]["MTUM"]
    assert keep["verdict"] == "KEEP_FOR_PROSPECTIVE"
    world(tmp_path, drift_etf=-0.004, n=160)
    rej = m.run(SPEC, tmp_path, None, False)["regions"]["US"]["etfs"]["MTUM"]
    assert rej["verdict"] == "REJECT"


def test_cost_lowers_mean_and_break_even_positive(tmp_path):
    world(tmp_path, drift_etf=0.003, n=120)
    d = m.run(SPEC, tmp_path, None, False)["regions"]["US"]["etfs"]["SPMO"]["full"]
    assert d["scenarios"]["bps50_divtax0.0"]["mean"] < d["scenarios"]["bps0_divtax0.0"]["mean"]
    assert d["breakEvenOneWayBps"] > 0


def test_short_history_is_source_blocked(tmp_path):
    world(tmp_path, n=20)
    assert m.run(SPEC, tmp_path, None, False)["regions"]["KR"]["etfs"]["161510"]["verdict"] == "SOURCE_BLOCKED"


def test_cli_without_execute_computes_nothing(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "iar_etf_v1.py"), "--spec", str(SPEC_PATH), "--inputs", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and "REFUSED" in (r.stderr + r.stdout)
