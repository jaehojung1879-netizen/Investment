"""시총·시장·헤드라인 자료. 여기의 가격, 주식 수, 문장은 모두 합성이며 네트워크를 쓰지 않는다."""
import hashlib
import importlib
import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from scripts import build_desk_feed as D

CAP = D.CAP  # 생성기가 실제로 쓰는 모듈과 같은 객체
NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
AS_OF = "2026-12-24"
IDS = {f"SY{i}": (1000 + i, f"Synthetic {i}") for i in range(1, 501)}


def sessions(n=80, end=date(2026, 12, 24)):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def yahoo_body(price=100.0, currency="USD", drift=0.0, splits=None, days=None):
    days = days or sessions()
    ts = [int(datetime(d.year, d.month, d.day, 14, 30, tzinfo=timezone.utc).timestamp()) for d in days]
    closes = [price * (1 + drift * (i - len(days) + 1)) for i in range(len(days))]
    return json.dumps({"chart": {"error": None, "result": [{"meta": {"currency": currency, "gmtoffset": -18000, "exchangeTimezoneName": "America/New_York"},
                                                              "timestamp": ts, "indicators": {"quote": [{"close": closes}]}, "events": {"splits": splits or {}}}]}}).encode()


def shares_body(shares, end="2026-10-20", filed="2026-10-28"):
    return json.dumps({"units": {"shares": [{"end": end, "val": shares, "filed": filed, "form": "10-Q", "accn": "0000000000-26-000001"}]}}).encode()


def site(n=500, caps=None, generated="2026-12-27T00:30:00Z", **over):
    caps = caps or {}
    rows = [{"ticker": f"SY{i}", "marketCap": caps.get(f"SY{i}", 6e12 / i), "sectorKo": "합성"} for i in range(1, n + 1)]
    return {"generatedAt": generated, "dataMode": "live", "indices": [{"symbol": "^GSPC", "history": [{"date": AS_OF, "close": 1}]}],
            "longTerm": {"regions": {"US": {"validationCrossSection": rows}}}, **over}


def source(caps=None, wrong=None, sec=True):
    """SEC와 Yahoo 흉내. 가격은 100, 주식 수는 시총/100이다."""
    def get(url, *a, **k):
        if "companyconcept" in url:
            if not sec:
                raise CAP.SourceError("HTTP_403")
            i = int(url.split("CIK")[1][:10]) - 1000
            value = (caps or {}).get(f"SY{i}", 6e12 / i) / 100
            return shares_body(value * (1.2 if wrong == f"SY{i}" else 1))
        if "finance" in url:
            return yahoo_body()
        raise CAP.SourceError("NO_NETWORK_IN_TESTS")
    return get


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    monkeypatch.setattr(D, "issuers", lambda *a: IDS)


def cap(s=None, saved=None, previous=(), **k):
    problems = []
    return D.build_cap(s or site(), {} if saved is None else saved, list(previous), NOW, problems, source(**k), IDS)


def test_five_issuers_confirmed_against_filed_shares():
    c = cap()
    assert c["state"] == "READY" and [r["ticker"] for r in c["top"]] == ["SY1", "SY2", "SY3", "SY4", "SY5"]
    assert all(abs(r["check"]["diffPct"]) < 0.1 and r["check"]["basis"] == "LIVE" for r in c["top"])
    assert c["gapToSixthPct"] == 20.0 and len(c["snapshot"]) == 20


def test_a_share_count_that_disagrees_blocks_the_list():
    c = cap(wrong="SY3")
    assert c["state"] == "BLOCKED" and c["reasons"] == ["SHARE_COUNT_CONFLICT"]


def test_an_understated_sixth_name_cannot_hide_outside_the_list():
    assert "BOUNDARY_NOT_SETTLED" in cap(caps={"SY6": 1.19e12, "SY5": 1.2e12}, wrong="SY6", s=site(caps={"SY6": 1.19e12, "SY5": 1.2e12}))["reasons"]


def test_without_sec_the_last_filed_shares_are_used_and_their_basis_is_named():
    saved = {}
    cap(saved=saved)
    c = cap(saved=saved, sec=False)
    assert c["state"] == "READY" and {r["check"]["basis"] for r in c["top"]} == {"SAVED"}
    assert cap(sec=False)["state"] == "UNVERIFIED"


@pytest.mark.parametrize("change,reason", [
    (dict(n=400), "TOO_FEW_NAMES"),
    (dict(generated="2026-12-24T18:00:00Z"), "INTRADAY_SOURCE"),
])
def test_material_that_cannot_be_a_closing_list_is_blocked(change, reason):
    c = cap(site(**change))
    assert c["state"] == "BLOCKED" and reason in c["reasons"]


def test_a_large_name_that_vanishes_from_the_source_blocks_the_list():
    s = site()
    s["longTerm"]["regions"]["US"]["validationCrossSection"][1]["marketCap"] = None
    assert "LARGE_NAME_MISSING" in cap(s, previous=[{"top": [{"issuerId": "CIK0000001002"}]}])["reasons"]


def test_share_classes_of_one_issuer_are_one_row_and_keep_one_security(monkeypatch):
    ids = {"GOOG": (1652044, "Alphabet C"), "GOOGL": (1652044, "Alphabet A"), "SY1": (1001, "S")}
    rows = [{"ticker": "GOOG", "marketCap": 4.0e12}, {"ticker": "GOOGL", "marketCap": 3.9e12}, {"ticker": "SY1", "marketCap": 3.95e12}]
    s = {"longTerm": {"regions": {"US": {"validationCrossSection": rows}}}}
    assert [(r["ticker"], r["mcap"]) for r in D.cap_table(s, ids)] == [("SY1", 3.95e12), ("GOOGL", 3.9e12)]


def test_the_history_is_append_only_and_a_blocked_day_leaves_no_row(tmp_path):
    f, c = tmp_path / "caps.jsonl", cap()
    D.append_caps(f, c, "t1")
    first = f.read_bytes()
    D.append_caps(f, {**c, "snapshot": []}, "t2")
    assert f.read_bytes() == first
    D.append_caps(f, {**cap(wrong="SY1"), "asOf": "2026-12-28"}, "t3")
    assert f.read_bytes() == first


def test_unfinished_and_weekend_bars_are_left_out():
    bars = {"2026-12-24": 1.0, "2026-12-26": 2.0, "2026-12-28": 3.0}
    assert list(D.settled("SPY", bars, datetime(2026, 12, 28, 18, tzinfo=timezone.utc))) == ["2026-12-24"]
    assert list(D.settled("SPY", bars, datetime(2026, 12, 28, 22, tzinfo=timezone.utc))) == ["2026-12-24", "2026-12-28"]
    assert list(D.settled("069500.KS", bars, datetime(2026, 12, 28, 7, tzinfo=timezone.utc))) == ["2026-12-24", "2026-12-28"]


def test_fomc_sentence_is_read_not_guessed():
    rss = ("<rss><channel><item><title>Federal Reserve issues FOMC statement</title><link>https://www.federalreserve.gov/a.htm</link>"
           "<pubDate>Wed, 09 Dec 2026 19:00:00 GMT</pubDate></item></channel></rss>").encode()

    def feed(sentence):
        return lambda url, *a: rss if url.endswith(".xml") else f"<p>the Committee {sentence}</p>".encode()
    raised = D.fed_items(NOW, feed("decided to raise the target range for the federal funds rate by 1/4 percentage point to 4 to 4-1/4 percent."))
    assert raised[0]["title"] == "연준이 기준금리를 4.00~4.25%로 올렸습니다" and raised[0]["eventDate"] == "2026-12-09"
    held = D.fed_items(NOW, feed("decided to maintain the target range for the federal funds rate at 4 to 4-1/4 percent."))
    assert "유지" in held[0]["title"]
    with pytest.raises(ValueError):
        D.fed_items(NOW, feed("issued a statement with other words."))


def brief(**over):
    row = {"id": "a", "kind": "INDUSTRY", "importance": 2, "title": "제목", "fact": "사실", "meaning": "뜻", "counter": "반론", "next": "다음",
           "eventDate": "2026-12-21", "expires": "2027-01-10", "source": {"label": "출처", "url": "https://www.sec.gov/x"}}
    return {"schema": "investment-desk-briefing-v1", "items": [{**row, **over}]}


def test_a_briefing_needs_a_known_source_plain_text_and_an_expiry():
    assert D.briefing_items(brief(), NOW)[0]["origin"] == "BRIEFING"
    assert D.briefing_items(brief(expires="2026-12-26"), NOW) == []
    for bad in (dict(title="<b>x</b>"), dict(source={"label": "x", "url": "https://evil.example/x"}), dict(source={"label": "x", "url": "http://www.sec.gov/x"}),
                dict(eventDate="2026-12-30"), dict(expires="2027-06-01"), dict(kind="TIP")):
        with pytest.raises(ValueError):
            D.briefing_items(brief(**bad), NOW)


def test_the_committed_briefing_is_valid():
    raw = json.loads(D.SEED_BRIEFING.read_text(encoding="utf-8"))
    assert len(D.briefing_items(raw, datetime.fromisoformat(raw["checkedAt"].replace("Z", "+00:00")))) == len(raw["items"])


def test_news_ranking_prefers_the_written_summary_and_limits_one_kind():
    def x(i, kind="COMPANY", weight=2.0, origin="AUTO", key=None):
        return D.item(kind, key or f"k{i}", f"t{i}", "f", "m", "c", "n", "2026-12-20", None, "s", None, weight, None, origin)
    out = D.rank_news([x(1, key="same"), x(2, key="same", origin="BRIEFING", weight=1.0)] + [x(i) for i in range(3, 9)] + [x(9, "MACRO", 1.0)], NOW)
    assert [n["kind"] for n in out].count("COMPANY") == 3 and any(n["kind"] == "MACRO" for n in out)
    assert D.rank_news([x(1, key="same"), x(2, key="same", origin="BRIEFING")], NOW)[0]["title"] == "t2"


def test_publish_survives_a_dead_source_and_a_failure_keeps_the_last_file(tmp_path):
    f, ledger = tmp_path / "site.json", tmp_path / "ledger"
    f.write_text(json.dumps(site()), encoding="utf-8")
    assert D.publish(f, ledger, NOW, source()) == 0
    folder = ledger / "research-strategies" / D.STUDY / "site"
    raw, status = (folder / "latest.json").read_bytes(), json.loads((folder / "publication-status.json").read_text())
    feed = json.loads(raw)
    assert status["result"] == "PUBLISHED" and status["latestSha256"] == hashlib.sha256(raw).hexdigest()
    assert {"미국 국채 금리", "연준 성명", "미국 경제분석국"} <= {p["item"] for p in feed["problems"]}
    assert not re.search(r'"(weight|targetPrice|order|recommendation|positionSize|buyPrice|sellPrice)":', raw.decode())  # 화면이 거부하는 이름
    f.write_text(json.dumps(site(dataMode="synthetic")), encoding="utf-8")
    assert D.publish(f, ledger, NOW, source()) == 1
    after = json.loads((folder / "publication-status.json").read_text())
    assert (folder / "latest.json").read_bytes() == raw and after["result"] == "FAILED" and after["latestSha256"] == status["latestSha256"]


def test_a_first_run_without_sec_uses_the_committed_share_counts(tmp_path, monkeypatch):
    seed, ledger, f = tmp_path / "seed.json", tmp_path / "ledger", tmp_path / "site.json"
    saved = {}
    cap(saved=saved)
    seed.write_text(json.dumps(saved), encoding="utf-8")
    f.write_text(json.dumps(site()), encoding="utf-8")
    monkeypatch.setattr(D, "SEED_SHARES", seed)
    assert D.publish(f, ledger, NOW, source(sec=False)) == 0
    c = json.loads((ledger / "research-strategies" / D.STUDY / "site/latest.json").read_text())["cap"]
    assert c["state"] == "READY" and {r["check"]["basis"] for r in c["top"]} == {"SAVED"}


def test_the_committed_share_counts_are_filed_values():
    rows = [r for v in json.loads(D.SEED_SHARES.read_text(encoding="utf-8")).values() for r in v]
    assert rows and all(r["val"] > 0 and r["end"] <= r["filed"] and r["form"] in ("10-K", "10-Q", "10-K/A", "10-Q/A") and re.fullmatch(r"\d{10}-\d\d-\d{6}", r["accn"]) for r in rows)


def test_an_artifact_of_another_shape_makes_no_outside_call(tmp_path):
    f = tmp_path / "site.json"
    f.write_text(json.dumps({"modelVersion": "m", "generatedAt": "2026-10-31T04:30:00+00:00"}))
    assert D.publish(f, tmp_path / "ledger", NOW, lambda *a, **k: pytest.fail("외부 호출")) == 1
    assert not (tmp_path / "ledger").exists()


def test_the_paper_ledger_calls_the_feed_and_survives_it(tmp_path, monkeypatch):
    update = importlib.import_module("scripts.update_ledger")
    for name in ("record_kr_selection_challenger", "record_kr_selection_challenger_v2"):
        monkeypatch.setattr(importlib.import_module(f"scripts.{name}"), "run_all", lambda *a: 0)
    monkeypatch.setattr(importlib.import_module("scripts.record_rp1_b_h1_state"), "run_isolated", lambda *a, **k: 0)
    monkeypatch.setattr("pipeline.datafeed.fetch_prices", lambda *a, **k: {})
    path, ledger, seen = tmp_path / "site.json", tmp_path / "ledger", []
    path.write_text(json.dumps({"modelVersion": "m", "generatedAt": "2026-10-31T04:30:00+00:00", "provenance": {"modelVersion": "m"}}))
    ledger.mkdir()

    def boom(*a, **k):
        raise RuntimeError("boom")
    for hook in (lambda *a, **k: seen.append(a) or 0, lambda *a, **k: 124, boom):
        monkeypatch.setattr(D, "run_isolated", hook)
        assert update.main([str(path), str(ledger)]) == 0
    assert seen == [(path, ledger)]


def test_the_weekly_briefing_changes_only_the_desk_folder(tmp_path, monkeypatch):
    import subprocess

    from scripts import publish_desk_briefing as weekly

    desk = weekly.desk
    seed = json.loads(desk.SEED_BRIEFING.read_text(encoding="utf-8"))
    assert len(weekly.check(seed, NOW)) == len(seed["items"])
    for bad in (dict(seed, items=seed["items"] + seed["items"][:1]), dict(seed, items=[dict(seed["items"][0], expires="2026-12-22")])):
        with pytest.raises(ValueError):
            weekly.check(bad, NOW)
    work, brief = tmp_path / "work", desk.SEED_BRIEFING.read_bytes()
    (work / "ledger/research-strategies/other").mkdir(parents=True)
    (work / "ledger/research-strategies/other/ledger.jsonl").write_text("{}\n")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(work), *args], check=True)

    def publish(site_file, ledger):
        (ledger / "research-strategies" / desk.STUDY / "site").mkdir(exist_ok=True)
        (ledger / "research-strategies" / desk.STUDY / "site/latest.json").write_text(json.dumps({"news": [{"origin": "BRIEFING"}]}))
        return 0
    monkeypatch.setattr(desk, "publish", publish)
    changed = weekly.update(work, brief, tmp_path / "site.json")
    assert changed == {f"{weekly.FOLDER}/briefing.json", f"{weekly.FOLDER}/site/latest.json"}
    (work / "ledger/research-strategies/other/ledger.jsonl").write_text("{1}\n")
    with pytest.raises(RuntimeError, match="다른 파일"):
        weekly.update(work, brief, tmp_path / "site.json")
