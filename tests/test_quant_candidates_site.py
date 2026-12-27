"""정량 후보군 화면: 게시 자료의 무결성, 근사 표시, 추천 항목 차단"""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "research/top5_free_data_ops_v1/paper/site"
JS = """
globalThis.crypto=require('node:crypto').webcrypto; const a=require('./app.js'), i=JSON.parse(require('fs').readFileSync(0,'utf8'));
const b=s=>new TextEncoder().encode(s);
a.parseQuant(b(i.latest),b(i.status),'main').then(r=>console.log(JSON.stringify({html:a.quantMarkup(r,null,i.market||'US',Date.parse(i.now))})))
 .catch(e=>console.log(JSON.stringify({error:e.message})));
"""


def show(p=None, now="2026-12-27", market="US", sha=None):
    p = p or json.loads((SITE / "latest.json").read_text()); raw = json.dumps(p, ensure_ascii=False)
    status = json.dumps({"latestSha256": sha or hashlib.sha256(raw.encode()).hexdigest()})
    r = subprocess.run(["node", "-e", JS], input=json.dumps(dict(latest=raw, status=status, now=now, market=market)), cwd=ROOT, capture_output=True, text=True, timeout=30, check=True)
    return json.loads(r.stdout)


def payload():
    return json.loads((SITE / "latest.json").read_text())


def test_published_files_agree_with_each_other():
    s = json.loads((SITE / "publication-status.json").read_text()); led = SITE.parent / "ledger.jsonl"
    assert s["latestSha256"] == hashlib.sha256((SITE / "latest.json").read_bytes()).hexdigest()
    assert s["ledgerSha256"] == hashlib.sha256(led.read_bytes()).hexdigest()


def test_list_is_labelled_approximate_and_shows_both_share_bases():
    h = show()["html"]
    assert "무료 자료 근사 명단" in h and "추천 아님" in h and h.count('class="quant-row"') == 20
    assert "회사 전체 주식 수로 시가총액을 다시 계산하면" in h and "후보 상태 · 확정 승인 전" in h and h.count("data-book=") == 9
    assert "45일" not in h and "45일" in show(now="2027-03-01")["html"]
    assert "미국 종목만" in show(market="KR")["html"]


@pytest.mark.parametrize("change", [
    lambda p: p["candidates"][0].update(targetPrice=1), lambda p: p.update(approximate=False), lambda p: p["candidates"].pop(),
    lambda p: p["candidates"][1].update(ticker=p["candidates"][0]["ticker"]), lambda p: p["extensions"][0].update(affectsScore=True), lambda p: p.update(status="BLOCKED_LOW_COVERAGE"),
])
def test_malformed_or_recommendation_like_payloads_are_not_shown(change):
    p = payload(); change(p)
    assert "error" in show(p)


def test_hash_mismatch_is_not_shown():
    assert "해시" in show(sha="0" * 64)["error"]


def test_blocked_month_shows_no_names():
    p = payload(); p.update(status="BLOCKED_LOW_COVERAGE", candidates=[], companyBasisLists=None, changes=None); h = show(p)["html"]
    assert "만들지 않았습니다" in h and "quant-row" not in h


def test_incomplete_performance_shows_a_reason_not_a_number():
    p = payload(); p["paper"].update(monthlyReceipts=1, firstReceipt="x", evaluation=dict(asOf="2027-01-08", books={
        "NEW_QUANT_TOP5": dict(phases={"0": dict(incomplete="SESSION_MISSING")}, startedPhases=0, averageReturnPct=None, incomplete="SEE_PHASES"),
        "SPY": dict(returnPct=1.5, maxDrawdownPct=-.5, start="2027-01-04", end="2027-01-08", incomplete=None)}))
    h = show(p)["html"]; row = lambda k: h.split(f'data-book="{k}"')[1].split("</tr>")[0]
    assert "거래일 가격 누락" in row("NEW_QUANT_TOP5") and "%" not in row("NEW_QUANT_TOP5") and "+1.50%" in row("SPY")


def test_text_from_the_payload_is_escaped():
    p = payload(); p["candidates"][0]["name"] = "<img src=x onerror=1>"
    assert "<img" not in show(p)["html"]
