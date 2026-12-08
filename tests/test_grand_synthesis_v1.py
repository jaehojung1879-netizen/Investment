"""grand-synthesis-batch-v1: synthetic only. No vendor file is read and no lock is taken against GitHub."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib

import numpy as np
import pandas as pd
import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("gs_run_batch", REPO / "research" / "grand_synthesis_v1" / "run_batch.py")
rb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rb)


@pytest.fixture(scope="module")
def synthetic():
    return rb.run_synthetic(rb.synthetic_world())


def test_synthetic_batch_fills_every_primary_slot(synthetic):
    assert set(synthetic["primary"]) == set(rb.PROTOCOL["multipleTesting"]["primaryFamily"])
    assert all(v["annPct"] is not None for v in synthetic["primary"].values())
    assert all(v["holmP"] >= (v["p"] or 0) for v in synthetic["primary"].values())


def test_one_missing_region_or_variant_blocks_only_itself(synthetic):
    assert synthetic["C"]["Emerging"]["class"] == "NOT_TESTED"
    assert synthetic["C"]["Japan"]["BIG_HiBM"]["full"]["annPct"] is not None
    assert synthetic["C"]["_signCount"]["BIG_HiBM"]["regions"] == 5
    assert synthetic["E"]["LiqScreen_ME_gt_NYSE20pct"]["class"] == "NOT_TESTED"
    assert synthetic["E"]["DecilesVW"]["excluded"] == {"NOT_IN_TIMELINE": 0, "LS_IDENTITY_UNMATCHED": 0}


def test_long_port_comes_from_the_vendor_identity_not_a_guess():
    d = pd.date_range("2000-01-31", periods=3, freq="ME")
    base = [("X", "01", t, 1.0) for t in d] + [("X", "10", t, 3.0) for t in d]
    up = pd.DataFrame(base + [("X", "LS", t, 2.0) for t in d], columns=["signalname", "port", "date", "ret"])
    down = pd.DataFrame(base + [("X", "LS", t, -2.0) for t in d], columns=up.columns)
    bad = pd.DataFrame(base + [("X", "LS", t, 0.5) for t in d], columns=up.columns)
    assert rb.long_port(up) == "10" and rb.long_port(down) == "01" and rb.long_port(bad) is None


def test_decay_regression_recovers_a_planted_post_publication_drop():
    rng = np.random.default_rng(1)
    rows = []
    for s in range(30):
        for m, date in enumerate(pd.period_range("1980-01", "2019-12", freq="M").astype(str)):
            per = "IN_SAMPLE" if m < 240 else "POST_SAMPLE_PRE_PUB" if m < 300 else "POST_PUB"
            mu = {"IN_SAMPLE": 0.005, "POST_SAMPLE_PRE_PUB": 0.004, "POST_PUB": 0.002}[per]
            rows.append((f"S{s}", date, mu + 0.001 * s / 30 + 0.01 * rng.standard_normal(), per))
    panel = pd.DataFrame(rows, columns=["signal", "date", "y", "period"])
    res = rb.within_ols(panel)
    assert res["POST_PUB"]["coefAnnPct"] == pytest.approx(-3.6, abs=0.6)
    assert res["POST_PUB"]["ratioToInSampleMean"] < 0


def test_a_mix_mean_equals_the_component_average_so_gains_must_come_from_risk():
    w = rb.synthetic_world()
    names = ["L_VALUE_BIG_HiBM", "L_MOM_BIG_HiPRIOR"]
    m = rb.mix(w["legs"], names)
    assert m.mean() == pytest.approx(np.mean([w["legs"][n].mean() for n in names]))
    div = rb.diversification(w["legs"], names, w["mkt"])
    assert div["mixTePct"] < div["meanComponentTePct"]


def test_digest_failure_isolates_only_the_blocks_that_need_that_file():
    files = {f for fs in rb.needed_files().values() for f in fs}
    st = {f: "OK" for f in files}
    st["Japan_5_Factors_CSV.zip"] = "SOURCE_DIGEST_MISMATCH"
    ready = rb.block_ready(st)
    assert ready["C:Japan"].startswith("Japan_5_Factors")
    assert all(v is None for k, v in ready.items() if k != "C:Japan")


def test_every_needed_file_is_pinned_in_a_gab_manifest():
    man = rb.manifest()
    missing = sorted({f for fs in rb.needed_files().values() for f in fs} - set(man))
    assert missing == []


class FakeLock:
    def __init__(self):
        self.calls = []

    def __call__(self, marker, document, head, branch):
        self.calls.append((head, branch))
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps(document))
        return {"lock": "BRANCH_MARKER_COMPARE_AND_SWAP", "branch": branch, "lockCommit": "lock-" + head}


class FakeGitHub:
    def __init__(self, app=None, author="owner", quote=True, lock_exists=False):
        self.app, self.author, self.quote, self.lock_exists, self.calls = app, author, quote, lock_exists, []
        self.auth_sha = ""

    def __call__(self, method, path, payload=None):
        self.calls.append((method, path))
        if method == "GET" and path == "repos/o/r":
            return 200, {"owner": {"login": "owner"}}
        if "issues/comments" in path:
            return 200, {"user": {"login": self.author}, "author_association": "OWNER",
                         "performed_via_github_app": self.app, "body": self.auth_sha if self.quote else "ok"}
        if "matching-refs" in path:
            return 200, ([{"ref": rb.LOCK_REF}] if self.lock_exists else [])
        if method == "POST":
            return (422, {}) if self.lock_exists else (201, {})
        if "git/ref/" in path:
            return 200, {"object": {"sha": "abc"}}
        raise AssertionError(path)


@pytest.fixture
def gated(tmp_path, monkeypatch):
    auth = {"repository": "o/r", "ownerLogin": "owner", "protocolSha256": rb.sha(rb.PROTOCOL_PATH),
            "harnessSha256": {rel: rb.sha(REPO / rel) for rel in rb.HARNESS},
            "acknowledgments": {a: True for a in rb.ACKNOWLEDGMENTS}, "executionBranch": "exec-branch"}
    path = tmp_path / "auth.json"
    path.write_text(json.dumps(auth))
    monkeypatch.setattr(rb, "AUTH_PATH", path)
    monkeypatch.setattr(rb, "RESULTS", tmp_path / "results")

    def git(*args):
        return "abc\n" if args[0] == "rev-parse" else ""
    return git, hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("kw,reason", [({"app": {"slug": "claude"}}, "THROUGH_AN_APP"),
                                       ({"author": "someone"}, "NOT_BY_THE_REPOSITORY_OWNER"),
                                       ({"quote": False}, "DOES_NOT_QUOTE"),
                                       ({"lock_exists": True}, "LOCK_ALREADY_EXISTS")])
def test_gate_refuses_before_anything_is_spent(gated, kw, reason):
    git, auth_sha = gated
    api = FakeGitHub(**kw)
    api.auth_sha = auth_sha
    lock = FakeLock()
    with pytest.raises(SystemExit, match=reason):
        rb.execute("1", pathlib.Path("/nonexistent"), git, api, fetcher=lambda inp: {}, lock=lock)
    assert not any(m == "POST" for m, _ in api.calls) and not lock.calls


def test_lock_precedes_values_and_a_failure_after_it_consumes_the_batch(gated, monkeypatch):
    git, auth_sha = gated
    api, lock = FakeGitHub(), FakeLock()
    api.auth_sha = auth_sha
    seen = {}

    def boom(inp, ready):
        seen["locked"] = lock.calls == [("abc", "exec-branch")]
        seen["marker"] = (rb.RESULTS / "grand-synthesis-batch-v1-execution-started.json").exists()
        raise RuntimeError("parse")
    monkeypatch.setattr(rb, "run_real", boom)
    ok = {f: "OK" for fs in rb.needed_files().values() for f in fs}
    with pytest.raises(SystemExit, match="FAILED_AFTER_LOCK_BATCH_CONSUMED"):
        rb.execute("1", pathlib.Path("/nonexistent"), git, api, fetcher=lambda inp: ok, lock=lock)
    assert seen == {"locked": True, "marker": True} and not any(m == "POST" for m, _ in api.calls)
    failure = json.loads((rb.RESULTS / "grand-synthesis-batch-v1-failure.json").read_text())
    assert failure["consumed"] is True and failure["lock"]["lockCommit"] == "lock-abc"
    with pytest.raises(SystemExit, match="ALREADY_STARTED"):
        rb.execute("1", pathlib.Path("/nonexistent"), git, api, fetcher=lambda inp: ok, lock=lock)


def test_no_input_at_all_spends_nothing(gated):
    git, auth_sha = gated
    api, lock = FakeGitHub(), FakeLock()
    api.auth_sha = auth_sha
    with pytest.raises(SystemExit, match="NOTHING_SPENT"):
        rb.execute("1", pathlib.Path("/nonexistent"), git, api, fetcher=lambda inp: {}, lock=lock)
    assert not any(m == "POST" for m, _ in api.calls) and not lock.calls


def test_real_github_wrapper_sends_the_full_path_once(monkeypatch):
    """Regression: the first wrapper prefixed "repos/<repository>" to a path that already started with "repos/", so the
    real gate read "repos/<repo>repos/<repo>/..." and refused (GITHUB_READ_FAILED_NOTHING_SPENT, 2026-12-07)."""
    import run_regime_policy_v1 as runner   # on sys.path via run_batch, as in the real call
    sent = []

    class Done:
        stdout, stderr = b"HTTP/2.0 200 OK\r\n\r\n{}", b""
    monkeypatch.setattr(runner.subprocess, "run", lambda cmd, **kw: sent.append(cmd) or Done())
    for path in ("repos/o/r", "repos/o/r/issues/comments/9", f"repos/o/r/git/matching-refs/{rb.LOCK_REF[5:]}"):
        assert rb.gh("GET", path) == (200, {})
    assert [c[5] for c in sent] == ["repos/o/r", "repos/o/r/issues/comments/9", f"repos/o/r/git/matching-refs/{rb.LOCK_REF[5:]}"]


def test_committed_authorization_pins_the_current_protocol_and_code():
    auth = json.loads((REPO / "docs/research-program/authorizations/grand-synthesis-batch-v1.json").read_text())
    assert auth["protocolSha256"] == rb.sha(rb.PROTOCOL_PATH)
    assert auth["harnessSha256"] == {rel: rb.sha(REPO / rel) for rel in rb.HARNESS}
    assert rb.PROTOCOL["execution"]["authorized"] is False
    assert auth["executionBranch"] == "claude/wonderful-goldberg-k5vc0j"
