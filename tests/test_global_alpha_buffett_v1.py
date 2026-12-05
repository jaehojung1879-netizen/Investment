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


RUNNER = "research/global_alpha_buffett_v1/code/run_e1_horizon.py"


def _run(args, cwd=ROOT):
    return subprocess.run([sys.executable, "-I", RUNNER, *args], cwd=cwd, capture_output=True, text=True)


def test_execute_refuses_without_authorization():
    r = _run(["--execute", "--study", "E1"])
    assert r.returncode != 0 and "NO_OWNER_AUTHORIZATION" in (r.stderr + r.stdout)
    assert not (PROG / "results").exists()


@pytest.mark.parametrize("args,code", [
    (["--execute", "--study", "E1", "--out", "/tmp/elsewhere"], "ARGV_MISMATCH"),
    (["--execute", "--study", "E9"], "UNKNOWN_STUDY"),
    (["--execute", "--study", "E1B", "extra"], "ARGV_MISMATCH"),
])
def test_execute_refuses_free_arguments(args, code):
    r = _run(args)
    assert r.returncode != 0 and code in (r.stderr + r.stdout)


@pytest.mark.parametrize("script,study", [("run_e2_jkp.py", "E2"), ("run_e4_buffett.py", "E4")])
def test_e2_e4_refuse_without_authorization_and_free_argv(script, study):
    path = f"research/global_alpha_buffett_v1/code/{script}"
    r = subprocess.run([sys.executable, "-I", path, "--execute", "--study", study], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "NO_OWNER_AUTHORIZATION" in (r.stderr + r.stdout)
    r = subprocess.run([sys.executable, "-I", path, "--execute", "--study", study, "--out", "x"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "ARGV_MISMATCH" in (r.stderr + r.stdout)
    assert not (PROG / "results").exists()


def test_e2_synthetic_cuts_thin_months_and_keeps_registered_denominator(tmp_path):
    r = subprocess.run([sys.executable, "-I", "research/global_alpha_buffett_v1/code/run_e2_jkp.py", "--synthetic", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    res = json.loads((tmp_path / "e2-result.json").read_text())
    assert res["evidenceClass"] == "SYNTHETIC_FIXTURE_NOT_EVIDENCE" and all(k.startswith("SYN_") for k in res["legs"])
    runs = list(res["validRuns"].values())
    assert sorted(r["vendorMonthsExcluded"] for r in runs) == [0, 0, 40]
    assert res["multiplicity"]["primaryFamilySizes"] == {"MEAN": 3, "VR": 9}
    assert res["multiplicity"]["allRegisteredTests"] == 3 * 2 * (1 + 7) and res["currency"].startswith("USD")
    # review 6205133085: inference only on registered horizons (h <= 60) and registered samples
    for leg in res["legs"].values():
        for sname, smp in leg["samples"].items():
            if smp.get("status"):
                continue
            for row in smp["horizons"]:
                if row["h"] > 60 and row["status"] == "OK":
                    assert "varianceRatioLoMacKinlayZ2" not in row and "permutationNullDescriptive" not in row
                    assert "bootstrapCi95" not in row and row["inference"].startswith("NOT_REPORTED")
            if sname not in ("MAXIMAL", "COMMON"):
                assert smp["meanTest"]["p"] is None and smp["meanTest"]["inference"].startswith("DESCRIPTIVE")
    maximal = next(iter(res["legs"].values()))["samples"]["MAXIMAL"]
    assert any(r["h"] == 84 and r["status"] == "OK" and r["nonOverlappingWindows"] >= 4 for r in maximal["horizons"])
    assert "overlapping h-month sums" in res["multiplicity"]["varianceRatioEstimator"]


def test_e4_synthetic_recovers_planted_alpha(tmp_path):
    r = subprocess.run([sys.executable, "-I", "research/global_alpha_buffett_v1/code/run_e4_buffett.py", "--synthetic", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    res = json.loads((tmp_path / "e4-result.json").read_text())
    assert res["evidenceClass"] == "SYNTHETIC_FIXTURE_NOT_EVIDENCE"
    m1 = res["regressions"]["M1|FULL"]
    assert m1["status"] == "OK" and abs(m1["alphaAnnual"] - 0.05) < 0.05 and abs(m1["loadings"]["Mkt-RF"]["beta"] - 1) < 0.3
    assert res["multiplicity"]["registeredTests"] == 23 and res["multiplicity"]["primaryFamilySize"] == 3
    assert "M2|POST_SAMPLE" not in res["regressions"] and "M1|LAST_5" not in res["regressions"]


def test_e4_preflight_reads_calendar_keys_only(tmp_path, monkeypatch):
    """review 6205133085: the structure preflight compounded AQR monthly returns into calendar years; it must only count months."""
    import aqr_monthly as aq
    import preflight_inputs as pf
    import run_e4_buffett as r4
    spec = json.loads((PROG / "prereg" / "buffett-annual-v2.json").read_text())
    dig = r4.synthetic_inputs(spec, tmp_path)
    for i in spec["inputs"]:
        i["sha256"] = dig[i["file"]]

    def forbidden(*a, **k):
        raise AssertionError("preflight touched return values")

    monkeypatch.setattr(aq, "calendar_years", forbidden)
    res = pf.preflight_annual(spec, tmp_path)
    assert res["status"] == "OK" and all(r["status"] == "OK" for r in res["rows"])
    assert aq.complete_years(["200101", "200112"] + [f"2002{m:02d}" for m in range(1, 13)]) == ["2002"]


def test_holm_and_by_treat_non_finite_p_as_one():
    import horizon_stats as hs
    for fn in (hs.holm, hs.benjamini_yekutieli):
        a = fn({"a": 0.01, "b": float("nan"), "c": None})
        assert a["b"] == 1.0 and a["c"] == 1.0 and a == fn({"a": 0.01, "b": 1.0, "c": 1.0})


def test_e4_registered_pairs_follow_degrees_of_freedom():
    import run_e4_buffett as r4
    spec = json.loads((PROG / "prereg" / "buffett-annual-v2.json").read_text())
    pairs = r4.registered_pairs(spec)
    assert len(pairs) == 23 and ("M1", "POST_SAMPLE") in pairs and ("M2", "POST_SAMPLE") not in pairs
    assert all(p in [f"{m}|{s}" for m, s in pairs] for p in spec["primaryTests"])
    assert spec["execution"]["requiredAuthorizationFlags"] == ["aqrDerivedStatisticsAccepted"]


def test_jkp_reader_rules(tmp_path):
    import jkp_monthly as jm
    html = tmp_path / "x.zip"
    html.write_bytes(b"<!doctype html>File not found")
    with pytest.raises(jm.InputRefused, match="NOT_A_ZIP"):
        jm.verified_csv(html, hashlib.sha256(html.read_bytes()).hexdigest())
    leg = {"200001": (0.1, 9), "200002": (0.1, 4), "200003": (0.1, 9), "200004": (0.1, 9), "200006": (0.1, 9)}
    mk = {m: (0.0, 1) for m in ("200001", "200002", "200003", "200004", "200006")}
    rf = set(mk) - {"200006"}
    assert jm.valid_run(leg, mk, rf, 5) == ["200003", "200004"]
    rows = [{"name": "a", "pf": "1.0", "date": "2000-01-31", "ret": "0.1", "n": "5"}] * 2
    with pytest.raises(jm.InputRefused, match="DUPLICATE_MONTH"):
        jm.series(rows, "a", "1.0", "n")


def test_annual_readers():
    import aqr_monthly as aq
    years = aq.calendar_years({**{f"2001{m:02d}": 0.01 for m in range(1, 13)}, **{f"2002{m:02d}": 0.01 for m in range(1, 12)}})
    assert list(years) == ["2001"] and years["2001"] == pytest.approx(1.01 ** 12 - 1)
    text = "x\n\nAnnual Factors: January-December\n,Mkt-RF,RF\n  2001,  1.0, 2.0\n  2002, 3.0, 4.0\n\n"
    t = fm.annual_table(text, "Annual Factors: January-December", ["RF"])
    assert t["__years__"] == ["2001", "2002"] and t["RF"] == [2.0, 4.0]
    with pytest.raises(fm.InputRefused, match="NON_CONSECUTIVE"):
        fm.annual_table(text.replace("2002", "2004"), "Annual Factors: January-December", ["RF"])


def test_xlsx_reader_needs_no_openpyxl_and_reads_shared_strings(tmp_path):
    """The AQR reader is standard-library only (openpyxl is not a repository dependency). Vendor workbooks use shared
    strings for headers and Excel serial dates; a round trip through the synthetic writer covers inline strings."""
    import hashlib
    import io
    import zipfile
    import aqr_monthly as aq
    import run_e4_buffett as e4
    data = e4.minimal_xlsx("S", [["note"], ["DATE", "USA"], ["01/31/2001", 0.5], ["02/28/2001", -0.25]])
    p = tmp_path / "a.xlsx"
    p.write_bytes(data)
    assert aq.monthly_column(p, hashlib.sha256(data).hexdigest(), "S", "USA") == {"200101": 0.5, "200102": -0.25}
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(buf, "w") as dst:
        for n in src.namelist():
            dst.writestr(n, src.read(n))
        m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        dst.writestr("xl/sharedStrings.xml", f'<sst xmlns="{m}"><si><t>DATE</t></si><si><t>USA</t></si></sst>')
    shared = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(shared)) as zf:
        sheet = zf.read("xl/worksheets/sheet1.xml").decode()
    sheet = sheet.replace('<c r="A2" t="inlineStr"><is><t>DATE</t></is></c>', '<c r="A2" t="s"><v>0</v></c>')
    sheet = sheet.replace('<c r="B2" t="inlineStr"><is><t>USA</t></is></c>', '<c r="B2" t="s"><v>1</v></c>')
    sheet = sheet.replace('<c r="A3" t="inlineStr"><is><t>01/31/2001</t></is></c>', '<c r="A3"><v>36922</v></c>')
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(shared)) as src, zipfile.ZipFile(out, "w") as dst:
        for n in src.namelist():
            dst.writestr(n, sheet if n == "xl/worksheets/sheet1.xml" else src.read(n))
    q = tmp_path / "b.xlsx"
    q.write_bytes(out.getvalue())
    assert aq.monthly_column(q, hashlib.sha256(out.getvalue()).hexdigest(), "S", "USA") == {"200101": 0.5, "200102": -0.25}
    with pytest.raises(aq.InputRefused, match="SHEET_NOT_FOUND"):
        aq.monthly_column(q, hashlib.sha256(out.getvalue()).hexdigest(), "T", "USA")


def test_execute_refuses_outside_repository_root(tmp_path):
    r = subprocess.run([sys.executable, "-I", str(ROOT / RUNNER), "--execute", "--study", "E1"], cwd=tmp_path,
                       capture_output=True, text=True)
    assert r.returncode != 0 and "CWD_NOT_REPOSITORY_ROOT" in (r.stderr + r.stdout)


def test_synthetic_run_is_labelled_and_complete(tmp_path):
    r = _run(["--synthetic", str(tmp_path)])
    assert r.returncode == 0, r.stderr
    res = json.loads((tmp_path / "e1-result.json").read_text())
    assert res["evidenceClass"] == "SYNTHETIC_FIXTURE_NOT_EVIDENCE" and all(k.startswith("SYN_") for k in res["legs"])
    mult = res["multiplicity"]
    assert mult["primaryFamilySizes"] == {"MEAN": 3, "VR": 9}
    assert mult["allRegisteredTests"] == 3 * 1 * (1 + 9)
    leg = next(iter(res["legs"].values()))["samples"]["COMMON"]
    assert leg["economics"]["portfolioType"] == "LONG_ONLY_UNLEVERED_SORT_LEG"
    assert {"cagrDifference", "informationRatio", "capm", "worstHoldingWindows", "costSensitivity"} <= set(leg["economics"])
    h12 = next(h for h in leg["horizons"] if h["h"] == 12)
    assert {"permutationExpectedWinRate", "iidGaussianImpliedWinRate", "varianceRatioLoMacKinlayZ2", "boundaryEffect"} <= set(h12)


def test_synthetic_output_never_inside_results():
    r = _run(["--synthetic", str(PROG / "results" / "x")])
    assert r.returncode != 0 and "SYNTHETIC_OUTPUT_INSIDE_RESULTS" in (r.stderr + r.stdout)
    assert not (PROG / "results").exists()


def test_registered_family_sizes_match_preregistration():
    import run_e1_horizon as run
    for name, nleg in (("horizon-structure-v2.json", 14), ("horizon-structure-largecap-v1.json", 13)):
        spec = json.loads((PROG / "prereg" / name).read_text())
        primary, every = run.test_keys(spec)
        assert len(primary["MEAN"]) == nleg and len(primary["VR"]) == 3 * nleg
        assert len(every) == nleg * 2 * 10
        assert all(v is None for v in every.values())
        pkt = json.loads((PROG / "approval" / ("approval-packet-e1-v2.json" if nleg == 14 else "approval-packet-e1b-v1.json")).read_text())
        assert pkt["registeredTests"] == {"primaryMEAN": nleg, "primaryVR": 3 * nleg, "allRegistered": len(every)}


def test_unmeasured_registered_test_keeps_its_slot():
    fam = {"a": 0.001, "b": None, "c": 0.02}
    adj = hs.holm(fam)
    assert adj["b"] == 1.0 and adj["a"] == pytest.approx(0.003)
    by = hs.benjamini_yekutieli(fam)
    assert set(by) == {"a", "b", "c"} and by["b"] == 1.0


def test_no_authorization_or_result_is_committed():
    for k in ("e1", "e1b", "e2", "e4"):
        assert not (PROG / "approval" / f"authorization-{k}.json").exists()
    assert not (PROG / "results").exists()
    for name in ("approval-packet-e1.json", "approval-packet-e1-v2.json", "approval-packet-e1b-v1.json",
                 "approval-packet-e2-v1.json", "approval-packet-e4-v2.json"):
        assert json.loads((PROG / "approval" / name).read_text())["historical_execution_authorized"] is False


def test_v1_packet_is_unexecutable():
    pkt = json.loads((PROG / "approval" / "approval-packet-e1.json").read_text())
    spec = json.loads((PROG / pkt["specFile"]).read_text())
    assert "argv" not in spec["execution"]
    assert any(hashlib.sha256((PROG / f).read_bytes()).hexdigest() != h for f, h in pkt["codeSha256"].items())
    import run_e1_horizon as run
    assert all(p.name != "horizon-structure-v1.json" for p in run.STUDIES.values())


@pytest.mark.parametrize("name", ["approval-packet-e1-v2.json", "approval-packet-e1b-v1.json", "approval-packet-e2-v1.json",
                                  "approval-packet-e4-v2.json"])
def test_v2_packet_digests_match_committed_files(name):
    pkt = json.loads((PROG / "approval" / name).read_text())
    assert hashlib.sha256((PROG / pkt["specFile"]).read_bytes()).hexdigest() == pkt["specSha256"]
    for f, h in pkt["codeSha256"].items():
        assert hashlib.sha256((ROOT / f).read_bytes()).hexdigest() == h, f
    man = {json.loads(x)["localName"]: json.loads(x)["sha256"] for f in sorted((PROG / "sources").glob("source-manifest*.jsonl"))
           for x in f.read_text().splitlines()}
    for i in pkt["inputs"]:
        assert man[i["file"]] == i["sha256"]
    for c in pkt["committedInputs"]:
        assert hashlib.sha256((ROOT / c["path"]).read_bytes()).hexdigest() == c["sha256"]
    spec = json.loads((PROG / pkt["specFile"]).read_text())
    assert pkt["argv"] == spec["execution"]["argv"] and pkt["lockRef"].startswith(pkt["lockRefPrefix"])
    tpl = pkt["authorizationTemplate"]
    assert tpl["specSha256"] == pkt["specSha256"] and tpl["inputSha256"] == {i["file"]: i["sha256"] for i in pkt["inputs"]}


def test_lock_prefixes_belong_to_studies_and_do_not_overlap():
    import run_e1_horizon as r1
    import run_e2_jkp as r2
    import run_e4_buffett as r4
    prefixes = []
    for run in (r1, r2, r4):
        for key, path in run.STUDIES.items():
            ex = json.loads(path.read_text())["execution"]
            assert ex["lockRefPrefix"] == run.LOCK_PREFIX[key] and ex["argv"] == ["--execute", "--study", key]
            assert ex["script"].endswith(pathlib_name(run))
            prefixes.append(ex["lockRefPrefix"])
    for a in prefixes:
        for b in prefixes:
            if a != b:
                assert not (b + "execution-lock").startswith(a), (a, b)


def pathlib_name(module) -> str:
    return Path(module.__file__).name


# ---------- execution gate on a throwaway repository with a bare origin ----------

def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


@pytest.fixture
def gated(tmp_path):
    import exec_gate as gate
    origin = tmp_path / "owner" / "Repo.git"
    origin.parent.mkdir()
    _git(tmp_path, "init", "--bare", "-q", str(origin))
    repo = tmp_path / "work"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "t")
    _git(repo, "remote", "add", "origin", str(origin))
    (repo / "code").mkdir()
    (repo / "code" / "run.py").write_text("print('x')\n")
    (repo / "inputs").mkdir()
    (repo / "inputs" / "a.zip").write_bytes(b"abc")
    (repo / ".gitignore").write_text("inputs/\n")
    ex = {"script": "code/run.py", "argv": ["--execute", "--study", "T"], "resultPath": "results/t/t-result.json",
          "authorizationPath": "approval/authorization-t.json", "inputDir": "inputs", "codeFiles": ["code/run.py"],
          "repository": "owner/repo", "lockRef": "refs/tags/prog-t-execution-lock", "lockRefPrefix": "refs/tags/prog-t-"}
    spec = {"studyId": "t", "execution": ex, "inputs": [{"file": "a.zip", "sha256": hashlib.sha256(b"abc").hexdigest()}]}
    (repo / "spec.json").write_text(json.dumps(spec))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "reviewed")
    reviewed = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    env = {"python": "3.0.0", "numpy": "0.0.0"}
    auth = {"historicalExecutionAuthorized": True, "studyId": "t",
            "specSha256": hashlib.sha256((repo / "spec.json").read_bytes()).hexdigest(), "argv": ex["argv"],
            "script": ex["script"], "resultPath": ex["resultPath"],
            "codeSha256": {"code/run.py": hashlib.sha256((repo / "code" / "run.py").read_bytes()).hexdigest()},
            "inputSha256": {"a.zip": spec["inputs"][0]["sha256"]}, "environment": env, "reviewedCommit": reviewed,
            "ownerApproval": {"approverGitHubLogin": "owner", "date": "2026-12-05"},
            "independentReview": {"reviewer": "independent reviewer", "reviewUrl": "https://github.com/owner/repo/pull/1#review-1",
                                  "reviewedCommit": reviewed,
                                  "specSha256": hashlib.sha256((repo / "spec.json").read_bytes()).hexdigest()}}
    (repo / "approval").mkdir()
    (repo / "approval" / "authorization-t.json").write_text(json.dumps(auth))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "authorize")

    def verify(argv=None, cwd=None, script=None, e=None):
        return gate.verify(repo, repo / "spec.json", ex["argv"] if argv is None else argv,
                           repo / "code" / "run.py" if script is None else script, repo if cwd is None else cwd,
                           env if e is None else e)
    return {"gate": gate, "repo": repo, "verify": verify, "spec": spec, "origin": origin}


def _refused(g, code, **kw):
    with pytest.raises(g["gate"].Refused) as err:
        g["verify"](**kw)
    assert err.value.code_name == code


def test_gate_accepts_then_locks_once(gated):
    g = gated
    ok = g["verify"]()
    assert ok["spec"]["studyId"] == "t"
    assert g["gate"].take_lock(g["repo"], g["spec"]) == "refs/tags/prog-t-execution-lock"
    _refused(g, "STUDY_ALREADY_LOCKED")
    with pytest.raises(g["gate"].Refused) as err:
        g["gate"].take_lock(g["repo"], g["spec"])
    assert err.value.code_name == "LOCK_NOT_ACQUIRED"


def test_gate_refuses_free_argv_script_cwd_and_environment(gated, tmp_path):
    g = gated
    _refused(g, "ARGV_MISMATCH", argv=["--execute", "--study", "T", "--out", "x"])
    _refused(g, "CWD_NOT_REPOSITORY_ROOT", cwd=tmp_path)
    _refused(g, "SCRIPT_PATH_MISMATCH", script=g["repo"] / "spec.json")
    _refused(g, "ENVIRONMENT_MISMATCH", e={"python": "3.0.1", "numpy": "0.0.0"})


def test_gate_refuses_dirty_tree_and_extra_change(gated):
    g = gated
    (g["repo"] / "code" / "run.py").write_text("print('changed')\n")
    _refused(g, "CODE_DIGEST_MISMATCH")
    _git(g["repo"], "checkout", "--", "code/run.py")
    (g["repo"] / "spec.json").write_text((g["repo"] / "spec.json").read_text() + " ")
    _refused(g, "AUTHORIZATION_FIELD_MISMATCH")
    _git(g["repo"], "checkout", "--", "spec.json")
    (g["repo"] / "notes.txt").write_text("x")
    _git(g["repo"], "add", "notes.txt")
    _refused(g, "WORKING_TREE_NOT_CLEAN")
    _git(g["repo"], "commit", "-qm", "unreviewed extra")
    _refused(g, "CHANGES_SINCE_REVIEW_BEYOND_AUTHORIZATION")


def test_gate_refuses_existing_result_and_changed_input(gated):
    g = gated
    (g["repo"] / "inputs" / "a.zip").write_bytes(b"abd")
    _refused(g, "INPUT_DIGEST_MISMATCH")
    (g["repo"] / "inputs" / "a.zip").write_bytes(b"abc")
    res = g["repo"] / "results" / "t"
    res.mkdir(parents=True)
    (res / "FAILED_AFTER_LOCK.json").write_text("{}")
    _refused(g, "RESULT_ALREADY_EXISTS")


def test_gate_refuses_missing_authorization_flag_and_changed_committed_input(gated):
    g = gated
    spec = json.loads((g["repo"] / "spec.json").read_text())
    spec["execution"]["requiredAuthorizationFlags"] = ["aqrDerivedStatisticsAccepted"]
    spec["committedInputs"] = [{"path": "code/run.py", "sha256": "0" * 64}]
    (g["repo"] / "spec2.json").write_text(json.dumps(spec))
    auth = json.loads((g["repo"] / "approval" / "authorization-t.json").read_text())
    auth["specSha256"] = hashlib.sha256((g["repo"] / "spec2.json").read_bytes()).hexdigest()
    auth["independentReview"]["specSha256"] = auth["specSha256"]
    (g["repo"] / "approval" / "authorization-t.json").write_text(json.dumps(auth))
    _git(g["repo"], "add", "-A")
    _git(g["repo"], "commit", "-qm", "variant")
    with pytest.raises(g["gate"].Refused) as err:
        g["gate"].verify(g["repo"], g["repo"] / "spec2.json", spec["execution"]["argv"], g["repo"] / "code" / "run.py", g["repo"],
                         {"python": "3.0.0", "numpy": "0.0.0"})
    assert err.value.code_name == "AUTHORIZATION_FLAG_NOT_ACCEPTED"
    auth["aqrDerivedStatisticsAccepted"] = True
    auth["reviewedCommit"] = subprocess.run(["git", "-C", str(g["repo"]), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    auth["independentReview"]["reviewedCommit"] = auth["reviewedCommit"]
    (g["repo"] / "approval" / "authorization-t.json").write_text(json.dumps(auth))
    _git(g["repo"], "commit", "-qam", "accept")
    with pytest.raises(g["gate"].Refused) as err:
        g["gate"].verify(g["repo"], g["repo"] / "spec2.json", spec["execution"]["argv"], g["repo"] / "code" / "run.py", g["repo"],
                         {"python": "3.0.0", "numpy": "0.0.0"})
    assert err.value.code_name == "COMMITTED_INPUT_DIGEST_MISMATCH"


def test_gate_binds_approver_reviewer_commit_and_spec():
    import exec_gate as gate
    sha = "a" * 64
    good = {"reviewedCommit": "c" * 40, "ownerApproval": {"approverGitHubLogin": "Owner", "date": "2026-12-05"},
            "independentReview": {"reviewer": "separate review session", "reviewUrl": "https://github.com/owner/repo/pull/1#r",
                                  "reviewedCommit": "c" * 40, "specSha256": sha}}
    gate.check_identities(good, "owner/repo", sha)

    def refused(code, mutate):
        a = json.loads(json.dumps(good))
        mutate(a)
        with pytest.raises(gate.Refused) as err:
            gate.check_identities(a, "owner/repo", sha)
        assert err.value.code_name == code

    refused("AUTHORIZATION_INCOMPLETE", lambda a: a.__setitem__("ownerApproval", "owner 2026-12-05"))
    refused("AUTHORIZATION_INCOMPLETE", lambda a: a["ownerApproval"].__setitem__("date", "<YYYY-MM-DD>"))
    refused("APPROVER_NOT_REPOSITORY_OWNER", lambda a: a["ownerApproval"].__setitem__("approverGitHubLogin", "someone"))
    refused("AUTHORIZATION_INCOMPLETE", lambda a: a.__setitem__("independentReview", "reviewer link"))
    refused("REVIEW_NOT_INDEPENDENT", lambda a: a["independentReview"].__setitem__("reviewer", "Claude Code session"))
    refused("REVIEW_URL_NOT_THIS_REPOSITORY", lambda a: a["independentReview"].__setitem__("reviewUrl", "https://example.com/r"))
    refused("REVIEW_COMMIT_MISMATCH", lambda a: a["independentReview"].__setitem__("reviewedCommit", "d" * 40))
    refused("REVIEW_SPEC_MISMATCH", lambda a: a["independentReview"].__setitem__("specSha256", "b" * 64))


def test_gate_refuses_missing_required_environment_key(gated):
    g = gated
    auth_path = g["repo"] / "approval" / "authorization-t.json"
    auth = json.loads(auth_path.read_text())
    auth["environment"] = {"python": "3.0.0"}  # numpy omitted: the gate must not silently stop comparing it
    auth_path.write_text(json.dumps(auth))
    _git(g["repo"], "commit", "-qam", "authorize without numpy")
    _refused(g, "ENVIRONMENT_KEYS_MISSING")


def test_failure_after_lock_covers_the_result_write(gated, monkeypatch):
    """review 6205133085: a failure in os.replace (after the lock) must leave FAILED_AFTER_LOCK and consume the study."""
    import os
    g = gated
    gate = g["gate"]
    monkeypatch.setattr(gate, "runtime_environment", lambda: {"python": "3.0.0", "numpy": "0.0.0"})
    spec_path = g["repo"] / "spec.json"
    spec = json.loads(spec_path.read_text())
    spec["evidenceClass"] = "SYNTHETIC_FIXTURE_NOT_EVIDENCE"

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    monkeypatch.setattr(gate, "verify", lambda *a, **k: {"spec": spec, "auth": {"specSha256": "x"}, "authSha256": "y", "head": "h"})
    with pytest.raises(OSError):
        gate.execute_study(g["repo"], spec_path, spec["execution"]["argv"], g["repo"] / "code" / "run.py", g["repo"],
                           spec["execution"]["lockRefPrefix"], lambda s, d: {"x": 1})
    failed = g["repo"] / "results" / "t" / "FAILED_AFTER_LOCK.json"
    assert failed.exists() and "disk full" in failed.read_text()
    assert not (g["repo"] / "results" / "t" / "t-result.json").exists()
    monkeypatch.undo()
    _refused(g, "RESULT_ALREADY_EXISTS")  # and the remote lock alone would refuse it too
    failed.unlink()
    _refused(g, "STUDY_ALREADY_LOCKED")


def test_gate_refuses_wrong_remote(gated):
    g = gated
    _git(g["repo"], "remote", "set-url", "origin", str(g["origin"].parent.parent / "other.git"))
    _refused(g, "REMOTE_NOT_REGISTERED_REPOSITORY")


def test_gate_refuses_a_lock_taken_by_another_spec_version(gated):
    g = gated
    _git(g["repo"], "push", "-q", "origin", "HEAD:refs/tags/prog-t-v2-lock")
    _refused(g, "STUDY_ALREADY_LOCKED")


# ---------- statistics and economics on invented series ----------

def test_lo_mackinlay_z2_size_and_direction():
    rng = np.random.default_rng(3)
    zs = [hs.lo_mackinlay_z2(rng.normal(0, 0.03, 600), 12)[0] for _ in range(200)]
    assert abs(np.mean(zs)) < 0.35
    e = rng.normal(0, 0.03, 3000)
    x = np.empty_like(e)
    x[0] = e[0]
    for t in range(1, len(e)):
        x[t] = 0.3 * x[t - 1] + e[t]
    z, p = hs.lo_mackinlay_z2(x, 12)
    assert z > 3 and p < 0.01
    assert hs.lo_mackinlay_z2(e, 1) == (None, None)


def test_identity_and_boundary_effect_are_separate():
    a, m = _iid(n=240)
    p = hs.horizon_point(a, m, 60)
    d = np.log1p(a) - np.log1p(m)
    assert p["annualisedLogExcessFullSampleIdentity"] == pytest.approx(12 * d.mean())
    assert p["boundaryEffect"] == pytest.approx(p["annualisedLogExcess"] - p["annualisedLogExcessFullSampleIdentity"])


def test_series_diagnostics_detects_volatility_clustering():
    rng = np.random.default_rng(5)
    s2, e, out = 0.03 ** 2, 0.0, []
    for _ in range(3000):
        s2 = 0.03 ** 2 * 0.02 + 0.08 * e * e + 0.90 * s2
        e = np.sqrt(s2) * rng.normal()
        out.append(e)
    dg = hs.series_diagnostics(np.array(out))
    assert dg["squaredAcf1"] > 0.05 and abs(dg["acf1"]) < 0.06
    assert dg["hacEffectiveSampleOfMonthlyMean"] > 0


def test_economics_known_values():
    import economics as ec
    r = np.full(120, 0.01)
    assert ec.cagr(r) == pytest.approx(1.01 ** 12 - 1)
    dd = ec.drawdown(np.array([0.1, -0.5, 0.0, 1.0, 0.0]))
    assert dd["maxDrawdown"] == pytest.approx(-0.5) and dd["longestMonthsBelowPeak"] == 2 and not dd["endsBelowPeak"]
    rng = np.random.default_rng(1)
    rm, rf = rng.normal(0.008, 0.045, 600), np.full(600, 0.002)
    leg = rf + 1.5 * (rm - rf)
    cp = ec.capm(leg, rm, rf)
    assert cp["beta"] == pytest.approx(1.5) and cp["alphaAnnual"] == pytest.approx(0.0, abs=1e-12)
    up = rm + 0.001
    be = ec.break_even_cost(up, rm)
    assert be == pytest.approx(12 * 0.001, rel=0.05)
    assert ec.break_even_cost(rm - 0.001, rm) is None
    assert ec.worst_windows(r[:24], r[:24], 36)["status"] == "NOT_ESTIMABLE_SAMPLE_SHORTER_THAN_WINDOW"
    out = ec.leg_economics(up, rm, rf)
    assert out["cagrDifference"] > 0 and out["costSensitivity"]["cagrDifferenceAfterAnnualCost"]["0.0000"] == pytest.approx(out["cagrDifference"])


# ---------- freeze guards and preflight ----------

def test_spec_freeze_guards(tmp_path):
    import build_prereg_v2 as b2
    spec = {"inputs": [{"file": "a.zip", "sha256": "1" * 64}], "x": 1}
    path, auth = tmp_path / "s.json", tmp_path / "auth.json"
    b2.write_spec(path, spec, auth)
    with pytest.raises(b2.FreezeRefused, match="PINNED_INPUT_DIGEST_WOULD_CHANGE"):
        b2.write_spec(path, {**spec, "inputs": [{"file": "a.zip", "sha256": "2" * 64}]}, auth)
    auth.write_text("{}")
    with pytest.raises(b2.FreezeRefused, match="SPEC_FROZEN_BY_AUTHORIZATION"):
        b2.write_spec(path, {**spec, "x": 2}, auth)
    import build_prereg as b1
    p = tmp_path / "v1.json"
    b1.dump(p, {"a": 1})
    with pytest.raises(SystemExit, match="FROZEN_V1_OUTPUT_WOULD_CHANGE"):
        b1.dump(p, {"a": 2})


def test_preflight_reports_structure_only(tmp_path):
    import preflight_inputs as pf
    bench = ",Mkt-RF,SMB,HML,RF\n202001, 1.0, 0, 0, 0.1\n202002, 2.0, 0, 0, 0.1\n\n"
    (tmp_path / "b.zip").write_bytes(_zip(bench))
    (tmp_path / "f.zip").write_bytes(_zip(FIXTURE))
    hb = hashlib.sha256((tmp_path / "b.zip").read_bytes()).hexdigest()
    hf = hashlib.sha256((tmp_path / "f.zip").read_bytes()).hexdigest()
    spec = {"studyId": "t", "benchmark": {"file": "b.zip"}, "inputs": [{"file": "b.zip", "sha256": hb}, {"file": "f.zip", "sha256": hf}],
            "legs": [{"legId": "L", "file": "f.zip", "table": "Value Weight Returns -- Monthly", "column": "Hi 10"}]}
    res = pf.preflight(spec, tmp_path)
    assert res["status"] == "OK" and res["rows"][1]["months"] == 2

    def no_float(o):
        if isinstance(o, dict):
            return all(no_float(v) for v in o.values())
        if isinstance(o, list):
            return all(no_float(v) for v in o)
        return not isinstance(o, float)
    assert no_float(res)
    spec["legs"][0]["column"] = "Med 40"
    assert pf.preflight(spec, tmp_path)["status"] == "FAIL"


OUTCOME_FUNCS = {"horizon_point", "bootstrap_ci", "iid_null_pvalues", "window_sums", "window_products", "variance_ratio", "monthly_table"}


@pytest.mark.parametrize("name", ["inspect_sources.py", "build_eligibility.py", "build_publication_timeline.py",
                                  "build_investment_mapping.py", "build_prereg.py", "build_prereg_v2.py", "fetch_sources.py"])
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


_PACKETS = {"E1": "approval-packet-e1-v2.json", "E1B": "approval-packet-e1b-v1.json", "E2": "approval-packet-e2-v1.json",
            "E4": "approval-packet-e4-v2.json"}


def test_only_e4_carries_an_execution_hold_and_it_is_independent_of_the_others():
    packets = {k: json.loads((PROG / "approval" / n).read_text())
               for k, n in _PACKETS.items()}
    assert {k for k, p in packets.items() if "executionHold" in p} == {"E4"}
    hold = packets["E4"]["executionHold"]
    assert hold["status"] == "RIGHTS_BLOCKED" and hold["specChanged"] is False
    assert set(hold["independentOf"]) == {"E1", "E1B", "E2"}
    assert "aqrDerivedStatisticsAccepted" in hold["reason"] and "cannot release" in hold["reason"]
    assert packets["E4"]["specSha256"] == "a200cb752e2a5734dbfeae805e3afbed62691842a3563a381a2a5d00e9a5545e"
    assert not (PROG / "approval" / "authorization-e4.json").exists()  # a hold means no approval commit exists


def test_every_packet_input_has_a_preservation_path_and_no_raw_bytes_in_git():
    for k, n in _PACKETS.items():
        pkt = json.loads((PROG / "approval" / n).read_text())
        pres = pkt["preservation"]
        assert pres["rawInPublicGit"] is False
        assert {r["file"]: r["sha256"] for r in pres["inputs"]} == {i["file"]: i["sha256"] for i in pkt["inputs"]}, k
        assert all(r["path"] and r["rights"] in ("NONE_STATED", "CC-BY-NC-4.0", "AQR_TERMS_OF_USE") for r in pres["inputs"])
        assert all(i["rawCommitted"] is False for i in pkt["inputs"])
    # no vendor zip/xlsx is tracked anywhere under the programme
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "research/global_alpha_buffett_v1"], capture_output=True, text=True).stdout
    assert not [x for x in tracked.splitlines() if x.lower().endswith((".zip", ".xlsx"))]
