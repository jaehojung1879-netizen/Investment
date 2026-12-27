"""네트워크·키 없이 도는 검사."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

OPS = Path(__file__).resolve().parents[1] / "research/top5_free_data_ops_v1/ops"
sys.path.insert(0, str(OPS))
import collect
import compare_basis
import events
import monthly
import paper
import repair
import rules
import run_month
import schedule
import scheduled
import signals as SG
import site_payload
import store

SIGN = json.loads((Path(rules.__file__).parent / "data/anchor.json").read_text())["sign"]
UTC = timezone.utc


def ts(x):
    return pd.Timestamp(x)


def fact(tag, start, end, val, filed, form="10-Q", accn="a"):
    return dict(tag=tag, start=ts(start) if start else pd.NaT, end=ts(end), val=float(val), filed=ts(filed), form=form, accn=accn, cik=1)


def firm(rows, asof):
    # 저장소 공용 환경에는 pyarrow가 없다. 파일 읽기만 대체하고 계산은 운용 코드를 그대로 쓴다.
    with mock.patch.object(SG.pd, "read_parquet", return_value=pd.DataFrame(rows)) as read:
        F = SG.Firm("facts", 1); read.assert_called_once_with("facts/1.pq"); return F.at(ts(asof))


class FakePx:
    def __init__(self, splits=()): self.sp = {"T": [(ts(d), k) for d, k in splits]}
    def adj(self, t, d): return float(np.prod([k for e, k in self.sp.get(t, []) if e > d]))


class Rules(unittest.TestCase):
    def frame(self, n=40):
        r = np.random.default_rng(1); raw = pd.DataFrame(r.normal(size=(n, 13)), index=[f"S{i}" for i in range(n)], columns=rules.FS)
        return raw, pd.Series("BusEq", raw.index), pd.Series(1e10, raw.index), pd.Series(np.arange(n, dtype=float), raw.index)

    def test_linked_issuer_uses_the_same_scale(self):
        raw, sec, cap, iss = self.frame(); raw.loc["S1"] = raw.loc["S0"]; iss["S1"] = iss["S0"]
        info, z = rules.rank(raw, SIGN, sec, cap, 1e9, iss)
        self.assertTrue(z["ShareIss1Y"].between(-.5, .5).all()); kept = [t for t in ("S0", "S1") if info["rank"][t] == info["rank"][t]]; self.assertEqual(len(kept), 1)
        p, _ = rules.percentiles(raw, SIGN); self.assertLess(abs(z.loc["S0", "ShareIss1Y"] - p.loc["S0", "ShareIss1Y"]), .06)

    def test_minimum_signals_sector_and_cap(self):
        raw, sec, cap, iss = self.frame(); raw.iloc[0, 7:] = np.nan; sec["S1"] = "Money"; cap["S2"] = 1e8; info, _ = rules.rank(raw, SIGN, sec, cap, 1e9, iss)
        self.assertTrue(info.loc[["S0", "S1", "S2"], "rank"].isna().all()); self.assertIn("FEWER_THAN_8", info.excluded["S0"]); self.assertEqual(info.excluded["S1"], "NOT_BUSEQ"); self.assertIn("MCAP", info.excluded["S2"])


class Universe(unittest.TestCase):
    def build(self, n):
        t = [f"S{i}" for i in range(n)]; px = pd.concat([pd.DataFrame(dict(t=t, ym=ym, ts=ts(d), c=10., v=np.arange(n, 0, -1.) * 1e6, adj=10.)) for ym, d in ((202610, "2026-10-30"), (202612, "2026-12-24"))])
        m = pd.DataFrame(dict(ticker=t, cik=range(n), common_verified=1, name="X Common Stock", first_trade="2000-01-01")); m.loc[0, ["common_verified", "name"]] = [0, "Q ETF"]; m.loc[1, ["common_verified", "name"]] = [0, "R Realty Common Stock"]; m.loc[3, ["common_verified", "first_trade"]] = [0, "2026-03-02"]; m.loc[4, ["common_verified", "name", "first_trade"]] = [0, "Z American Depositary Shares", "2026-03-02"]
        return run_month.universe(px, m[m.ticker != "S5"], 202612)

    def test_rank_counts_common_stocks_only(self):
        u = self.build(1100); self.assertEqual(len(u), 1000); self.assertFalse({"S0", "S1", "S4", "S5"} & set(u.index)); self.assertIn("S3", u.index); self.assertIn("S1003", u.index); self.assertNotIn("S1004", u.index); self.assertEqual(u.attrs["unmapped"], ["S5"])

    def test_short_price_data_stops_the_run(self):
        with self.assertRaises(SystemExit): self.build(900)


class Signals(unittest.TestCase):
    def test_filing_after_asof_is_invisible(self):
        F = firm([fact("Assets", None, "2025-12-31", 1, "2026-02-01", "10-K"), fact("Assets", None, "2025-12-31", 9, "2026-12-27", "10-K/A")], "2026-12-24"); self.assertEqual(F.B[("Assets", ts("2025-12-31"))][0], 1.)

    def test_split_moves_shares_only_from_its_date(self):
        rows = [fact("EntityCommonStockSharesOutstanding", None, "2025-05-01", 100, "2025-05-02"), fact("EntityCommonStockSharesOutstanding", None, "2026-05-01", 990, "2026-05-02")]; F = firm(rows, "2026-12-24"); px = FakePx([("2025-09-01", 10)])
        self.assertEqual(SG.shares(F, px, "T", 202506, None), 1000.); self.assertAlmostEqual(SG.shares(F, px, "T", 202606, None) / SG.shares(F, px, "T", 202506, None) - 1, -.01)

    def test_quarters_come_from_cumulative_reports(self):
        rows = [fact("Revenues", "2025-01-01", "2025-03-31", 10, "2025-05-01"), fact("Revenues", "2025-01-01", "2025-06-30", 22, "2025-08-01"), fact("Revenues", "2025-01-01", "2025-09-30", 36, "2025-11-01"), fact("Revenues", "2025-01-01", "2025-12-31", 52, "2026-02-01", "10-K")]
        self.assertEqual(SG.quarters(firm(rows, "2026-12-24"), ["Revenues"], "ytd").tolist(), [10, 12, 14, 16])

    def test_share_count_filed_in_thousands_is_repaired(self):
        self.assertEqual(SG.unitfix(155.9e3, 155e6), 155.9e6); self.assertEqual(SG.unitfix(155.9e6, 155e6), 155.9e6)

    def test_unit_guard_uses_traded_value(self):
        self.assertEqual(run_month.unit_guard(272590.654, 50., 3e9), 272590654.); self.assertEqual(run_month.unit_guard(1.5e11, 60., 3e9), 1.5e11); self.assertEqual(run_month.unit_guard(1.5e14, 60., 3e9), 1.5e11); self.assertEqual(run_month.unit_guard(1.4e10, 345., 2e11), 1.4e10)

    def test_surprise_needs_history_and_matches_formula(self):
        q = pd.date_range("2020-03-31", periods=26, freq="QE"); x = pd.Series(np.random.default_rng(2).normal(size=26).cumsum(), q); g = x - x.shift(4); s = g - pd.concat([g.shift(i) for i in range(1, 9)], axis=1).mean(axis=1)
        self.assertAlmostEqual(SG.surprise(x, q[-1]), s.iloc[-1] / s.iloc[-9:-1].std(ddof=1)); self.assertTrue(np.isnan(SG.surprise(x.iloc[:5], q[4])))


T20 = "ABCDEFGHIJKLMNOPQRST"


def make_list(month=202612, asof="2026-12-31", names=T20, **over):
    """종목별 근거까지 갖춘 정상 명단"""
    top = [dict(ticker=t, score=90. - i, signals=12, nearMcapCut=False, name=f"{t} Inc", issuer=f"CIK{ord(t):010d}", sic="7372", price=10., priceDate=asof, mcapBn=20., fiscalYearEnd="2025-12-31", annualFiled="2026-02-20", annualAccession="a", quarterEnd="2026-09-30", quarterFiled="2026-11-05", percentiles={f: 60. for f in rules.FS[:12]}, contributions={f: .83 for f in rules.FS[:12]},
                shareBasisConflict=None, companyBasis=dict(score=90. - i, rank=i + 1)) for i, t in enumerate(names)]
    return {**dict(signalMonth=month, asOf=asof, status="APPROXIMATE", ruleVersion="x", codeSha256="y", lastPrice=f"{asof} 21:00:00", coverage=dict(universe=1000, eightSignals=952), inputs=dict(facts="f"), companyBasisLists={f"top{n}": list(names[:n]) for n in (5, 10, 20)}, lists={f"top{n}": top[:n] for n in (5, 10, 20)}), **over}


NOW = datetime(2026, 12, 31, 22, 0, tzinfo=UTC)
CTX = dict(ranking={t: dict(rank=i + 1, excluded=None) for i, t in enumerate(T20)}, inputs=dict(facts="f"), commit="c", alternate=dict(basis="COMPANY", lists={}), missing={})


def prices(a, b, growth=None, names=tuple(T20) + paper.OLD5 + paper.AI5 + paper.ETFS):
    i = [ts(d) for d in paper.sessions(date.fromisoformat(a), date.fromisoformat(b))]
    return pd.DataFrame({t: 100 * (1 + (growth or {}).get(t, 0.)) ** np.arange(len(i)) for t in dict.fromkeys(names)}, i)


class Paper(unittest.TestCase):
    L = make_list()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p = f"{self.tmp.name}/l.jsonl"

    def test_calendar(self):
        self.assertEqual(paper.last_session(202612), date(2026, 12, 31)); self.assertEqual(paper.next_session(date(2026, 12, 31)), date(2027, 1, 4)); self.assertIn(date(2027, 3, 26), paper.holidays(2027)); self.assertIn(date(2027, 12, 24), paper.holidays(2027)); self.assertEqual(paper.last_session(202705), date(2027, 5, 28))

    def test_no_backdating_no_duplicate_no_tampering(self):
        p = self.p
        for bad in (datetime(2026, 12, 31, 20, 0, tzinfo=UTC), datetime(2027, 1, 4, 14, 0, tzinfo=UTC)):
            with self.assertRaises(SystemExit): paper.receipt(self.L, p, bad)
        with self.assertRaises(SystemExit): paper.receipt({**self.L, "asOf": "2026-12-24"}, p, NOW)
        r = paper.receipt(self.L, p, NOW); self.assertEqual((r["startPhase"], r["executionSession"]), (0, "2027-01-04"))
        with self.assertRaises(SystemExit): paper.receipt(self.L, p, NOW)
        self.assertEqual(len(paper.read(p)), 1); t = Path(p).read_text(); Path(p).write_text(t.replace('"A"', '"Z"'))
        with self.assertRaises(SystemExit): paper.read(p)

    def test_blocked_list_has_no_holdings_anywhere(self):
        b = {**self.L, "status": "BLOCKED_LOW_COVERAGE", "lists": {}}; r = paper.receipt(b, self.p, NOW, CTX); self.assertIsNone(r["holdings"]); self.assertIsNone(r["evidence"]); s = site_payload.build(b, self.p); self.assertEqual(s["candidates"], []); self.assertIsNone(s["companyBasisLists"]); self.assertIn("추천 아님", s["label"])

    def test_performance_costs_and_missing_price(self):
        r = [paper.receipt(self.L, self.p, NOW)]; D = prices("2027-01-04", "2027-01-08", {t: .1 for t in T20}); q = paper.performance(r, D)["0"]
        self.assertAlmostEqual(q["returnPct"], round((1.1 ** 4 * .9975 - 1) * 100, 2)); self.assertEqual(q["benchmarksNet"]["QQQ"]["returnPct"], -.1); self.assertEqual(q["benchmarkPct"], 0); self.assertEqual(paper.performance(r, D.drop(columns="C"))["0"], dict(incomplete="INVALID_PRICE", detail=["C"]))
        for bad in (0., -1., np.inf, np.nan):
            X = D.copy(); X.loc[X.index[2], "B"] = bad; self.assertEqual(paper.performance(r, X)["0"]["incomplete"], "INVALID_PRICE")

    def test_first_day_cost_counts_as_drawdown(self):
        r = [paper.receipt(self.L, self.p, NOW)]; self.assertEqual(paper.performance(r, prices("2027-01-04", "2027-01-08"))["0"]["maxDrawdownPct"], -.25)

    def test_missing_session_is_never_a_normal_result(self):
        r = [paper.receipt(self.L, self.p, NOW)]; D = prices("2027-01-04", "2027-01-15"); q = paper.performance(r, D.drop(ts("2027-01-07")))["0"]; self.assertEqual((q["incomplete"], q["detail"]), ("SESSION_MISSING", ["2027-01-07"])); self.assertNotIn("returnPct", q)
        self.assertEqual(paper.performance(r, D.loc[:"2027-01-12"], through=date(2027, 1, 15))["0"]["incomplete"], "SESSION_MISSING")
        for X in (D.iloc[::-1], pd.concat([D, D.iloc[:1]]).sort_index()):
            with self.assertRaises(ValueError): paper.performance(r, X)

    def test_missing_or_blocked_quarter_stops_the_phase(self):
        r = [paper.receipt(self.L, self.p, NOW)]; D = prices("2027-01-04", "2027-04-09"); self.assertEqual(paper.performance(r, D)["0"], dict(incomplete="RECEIPT_MISSING", detail=[202703]))
        b = paper.receipt({**make_list(202703, "2027-03-31"), "status": "BLOCKED_LOW_COVERAGE", "lists": {}}, self.p, datetime(2027, 3, 31, 22, tzinfo=UTC), CTX); self.assertEqual(paper.performance(r + [b], D)["0"], dict(incomplete="BLOCKED_RECEIPT", detail=[202703]))

    def test_rebalance_cost_uses_drifted_weights_and_reasons_are_recorded(self):
        paper.receipt(self.L, self.p, NOW, CTX); names = "FBCDEAGHIJKLMNOPQRSU"; ctx = {**CTX, "ranking": {**{t: dict(rank=i + 1, excluded=None) for i, t in enumerate(names)}, "T": dict(rank=None, excluded="FEWER_THAN_8_SIGNALS")}}
        r = paper.receipt(make_list(202703, "2027-03-31", names), self.p, datetime(2027, 3, 31, 22, tzinfo=UTC), ctx); q = r["reasons"]; self.assertEqual((q["top5"]["F"], q["top5"]["B"], q["top5"]["A"]), ("REPLACE_IN", "HOLD", "DROP:RANK_6_BELOW_5")); self.assertEqual(q["top20"]["T"], "DROP:FEWER_THAN_8_SIGNALS"); self.assertEqual(paper.read(self.p)[0]["reasons"]["top5"]["A"], "NEW")
        out = paper.performance(paper.read(self.p), prices("2027-01-04", "2027-04-09"))["0"]; self.assertAlmostEqual(out["returnPct"], round((.9975 * (1 - .4 * .0025) - 1) * 100, 2))

    def test_stale_duplicate_missing_or_inconsistent_lists_are_refused(self):
        def bad(f):
            x = json.loads(json.dumps(self.L)); f(x)
            with self.assertRaises(ValueError): paper.receipt(x, self.p, NOW, CTX)
            self.assertFalse(Path(self.p).exists())
        T = lambda x: x["lists"]["top20"]
        def sync(x):
            for n in (5, 10): x["lists"][f"top{n}"] = T(x)[:n]
        bad(lambda x: x.update(lastPrice="2026-12-24 21:00:00")); bad(lambda x: x["coverage"].update(eightSignals=899)); bad(lambda x: x["coverage"].update(universe=999)); bad(lambda x: x["lists"]["top5"].reverse()); bad(lambda x: x["lists"].update(top10=T(x)[1:11]))
        bad(lambda x: (T(x)[7].update(ticker="A"), sync(x))); bad(lambda x: (T(x)[3].update(signals=7), sync(x))); bad(lambda x: (T(x)[3].update(priceDate="2026-12-30"), sync(x))); bad(lambda x: (T(x)[3].update(price=None), sync(x))); bad(lambda x: (T(x)[3].update(quarterFiled="2027-01-02"), sync(x))); bad(lambda x: (T(x)[3].update(issuer=T(x)[2]["issuer"]), sync(x))); bad(lambda x: (T(x)[19].update(score=999.), sync(x)))

    def test_lost_tail_is_detected(self):
        paper.receipt(self.L, self.p, NOW, CTX); paper.receipt(make_list(202701, "2027-01-29"), self.p, datetime(2027, 1, 29, 22, tzinfo=UTC), CTX); lines = Path(self.p).read_text().splitlines(True); Path(self.p).write_text(lines[0])
        with self.assertRaises(SystemExit): paper.read(self.p)
        Path(self.p).write_text("".join(lines)); paper.read(self.p); paper.head_path(self.p).unlink()
        with self.assertRaises(SystemExit): paper.read(self.p)

    def test_ai_book_stays_a_candidate_until_the_user_approves(self):
        r = paper.register(self.p, {"x.csv": "h"}, datetime(2026, 12, 27, 5, tzinfo=UTC)); self.assertEqual(r["aiEdge01"]["status"], "CANDIDATE_NOT_SEALED"); self.assertNotIn("holdings", r)
        paper.receipt(self.L, self.p, NOW, CTX); D = prices("2027-01-04", "2027-02-05", {"MSFT": .01}); now = datetime(2027, 1, 29, 21, tzinfo=UTC); e = paper.evaluate(paper.read(self.p), D, now); self.assertEqual(set(e["books"]), set(paper.BOOKS)); self.assertEqual(e["books"]["AI_EDGE_01_TOP5"], dict(incomplete="CANDIDATE_AWAITING_USER_APPROVAL")); self.assertEqual(e["asOf"], "2027-01-28"); self.assertEqual(e["books"]["OLD_QUANT_TOP5"]["returnPct"], -.25); self.assertEqual(e["books"]["SPMO"]["returnPct"], -.1)
        with self.assertRaises(SystemExit): paper.register(self.p)
        with self.assertRaises(SystemExit): paper.approve_ai(self.p, " ", now)
        a = paper.approve_ai(self.p, "owner", now); self.assertEqual(a["executionSession"], "2027-02-01")      # 승인 당일 종가로는 진입하지 못한다
        self.assertEqual(paper.evaluate(paper.read(self.p), D, now)["books"]["AI_EDGE_01_TOP5"]["incomplete"], "NOT_STARTED"); b = paper.evaluate(paper.read(self.p), D, datetime(2027, 2, 5, 22, tzinfo=UTC))["books"]["AI_EDGE_01_TOP5"]; self.assertEqual(b["start"], "2027-02-01"); self.assertGreater(b["returnPct"], b["pairedOldQuantTop5"]["returnPct"])
        with self.assertRaises(SystemExit): paper.approve_ai(self.p, "owner", now)
        with tempfile.TemporaryDirectory() as d:
            paper.register(f"{d}/l"); self.assertEqual(paper.approve_ai(f"{d}/l", "owner", datetime(2026, 12, 28, 12, tzinfo=UTC))["executionSession"], "2026-12-28")

    def predictions(self, d, entry="2026-12-28", ends=("2027-03-29", "2027-06-28", "2027-12-28")):
        f = Path(d) / "q.csv"; f.write_text("\n".join(["ticker,horizon_m,entry_rule,end_date,created_utc,p"] + [f"{t},{h},{entry} 종가,{e},2026-12-27T01:33:07Z,45" for t in "AB" for h, e in zip((3, 6, 12), ends)]), encoding="utf-8-sig"); h = hashlib.sha256(f.read_bytes()).hexdigest()
        reg = dict(aiEdge01=dict(sourceSha256={"q.csv": h}, predictions=6)); return f, reg

    def test_approval_time_entry_date_and_horizons(self):
        with tempfile.TemporaryDirectory() as d:
            f, reg = self.predictions(d); q = paper.ai_predictions([f], reg); self.assertEqual((q["count"], q["companies"], [h["count"] for h in q["horizons"]]), (6, 2, [2, 2, 2])); self.assertNotIn("45", json.dumps(q["horizons"]))
            paper.register(f"{d}/a", {}, datetime(2026, 12, 27, 5, tzinfo=UTC)); a = paper.approve_ai(f"{d}/a", "owner", datetime(2026, 12, 27, 7, tzinfo=UTC), "2026-12-27T05:57:37Z", q); self.assertEqual((a["executionSession"], a["approvedAt"], a["createdAt"], a["realAccount"], a["note"]), ("2026-12-28", "2026-12-27T05:57:37Z", "2026-12-27T07:00:00Z", False, None)); self.assertEqual([h["end"] for h in a["predictions"]["horizons"]], ["2027-03-29", "2027-06-28", "2027-12-28"]); self.assertEqual(a["etfComparators"], list(paper.ETFS))
            paper.register(f"{d}/b", {}, datetime(2026, 12, 27, 5, tzinfo=UTC)); b = paper.approve_ai(f"{d}/b", "owner", datetime(2026, 12, 28, 13, 31, tzinfo=UTC), "2026-12-27T05:57:37Z", q); self.assertEqual((b["executionSession"], [h["end"] for h in b["predictions"]["horizons"]]), ("2026-12-29", ["2027-03-29", "2027-06-29", "2027-12-29"])); self.assertIn("바꾸지 않았다", b["note"])      # 승인이 일렀어도 등록이 늦으면 소급하지 않는다
            paper.register(f"{d}/c", {}, NOW)
            with self.assertRaises(SystemExit): paper.approve_ai(f"{d}/c", "owner", NOW, "2027-01-01T00:00:00Z", q)
            f.write_text(f.read_text().replace("45", "55"))
            with self.assertRaises(SystemExit): paper.ai_predictions([f], reg)
            with self.assertRaises(SystemExit): paper.ai_predictions([], reg)

    def test_the_two_candidate_sets_are_not_the_same_books(self):
        self.assertNotEqual(set(paper.OLD5), set(paper.AI5)); self.assertEqual(len(paper.BOOKS), 9); prev = json.loads((OPS / "data/previous_list_20261224.json").read_text()); self.assertEqual(tuple(prev["lists"]["top5"]), paper.OLD5); self.assertTrue(set(paper.AI5) <= set(prev["lists"]["top20"])); self.assertNotIn("ASML", prev["lists"]["top20"])

    def test_schedule(self):
        self.assertEqual(schedule.resolve("", NOW), ("yes", 202612)); self.assertEqual(schedule.resolve("", datetime(2027, 1, 2, 3, tzinfo=UTC)), ("yes", 202612)); self.assertEqual(schedule.resolve("", datetime(2027, 1, 15, tzinfo=UTC))[0], "no")


class Store(unittest.TestCase):
    """원격은 임시 폴더의 빈 git 저장소다"""
    P = "a/paper"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.d = Path(self.tmp.name); self.remote = f"file://{self.d}/remote.git"; g = lambda *a, **k: subprocess.run(["git", *a], check=True, capture_output=True, **k)
        g("init", "-q", "--bare", "-b", "main", str(self.d / "remote.git")); g("config", "uploadpack.allowFilter", "true", cwd=self.d / "remote.git"); w = self.d / "seed"; g("init", "-q", "-b", "main", str(w)); (w / "README").write_text("x"); g("add", ".", cwd=w); g("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x", cwd=w); g("push", "-q", self.remote, "main", cwd=w); self.g = g

    def test_restore_after_losing_everything_and_no_second_receipt(self):
        A, B = self.d / "A", self.d / "B"; paper.register(A / store.LEDGER, {}, NOW); store.publish(self.remote, "main", self.P, A, "1"); r = paper.receipt(make_list(), A / store.LEDGER, NOW, CTX); out = store.publish(self.remote, "main", self.P, A, "2"); self.assertTrue(out["changed"]); self.assertFalse(store.publish(self.remote, "main", self.P, A, "3")["changed"]); shutil.rmtree(A)
        back = store.restore(self.remote, "main", self.P, B); self.assertEqual((back["records"], back["lastDigest"], back["commit"]), (2, r["digest"], out["commit"]))
        with self.assertRaises(SystemExit): paper.receipt(make_list(), B / store.LEDGER, NOW, CTX)
        self.assertEqual(store.verify(self.remote, "main", self.P), dict(commits=2, records=2, lastDigest=r["digest"]))

    def test_a_shorter_or_different_ledger_is_never_stored(self):
        A, B = self.d / "A", self.d / "B"; paper.register(A / store.LEDGER, {}, NOW); paper.receipt(make_list(), A / store.LEDGER, NOW, CTX); store.publish(self.remote, "main", self.P, A, "1"); paper.register(B / store.LEDGER, {}, NOW)
        with self.assertRaises(SystemExit): store.publish(self.remote, "main", self.P, B, "2")
        shutil.rmtree(B); paper.receipt(make_list(), B / store.LEDGER, NOW)
        with self.assertRaises(SystemExit): store.publish(self.remote, "main", self.P, B, "2")
        with self.assertRaises(SystemExit): store.restore(self.remote, "main", self.P, B)

    def test_verify_finds_a_record_removed_from_history(self):
        A = self.d / "A"; paper.register(A / store.LEDGER, {}, NOW); paper.receipt(make_list(), A / store.LEDGER, NOW, CTX); store.publish(self.remote, "main", self.P, A, "1"); w = self.d / "w"; self.g("clone", "-q", self.remote, str(w)); f = w / self.P / store.LEDGER; first = f.read_text().splitlines(True)[0]; f.write_text(first); h = json.loads(first)
        paper.head_path(f).write_text(json.dumps(dict(records=1, lastDigest=h["digest"], lastCreatedAt=h["createdAt"]))); self.g("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qam", "cut", cwd=w); self.g("push", "-q", cwd=w); store.restore(self.remote, "main", self.P, self.d / "C")      # 사슬과 머리 기록이 함께 잘리면 복원만으로는 모른다
        with self.assertRaises(SystemExit): store.verify(self.remote, "main", self.P)


    def test_migration_keeps_every_byte_and_closes_the_old_place(self):
        A, Q = self.d / "A", "ledger/new"; r = paper.register(A / store.LEDGER, {}, NOW); store.publish(self.remote, "main", self.P, A, "1"); src, dst = (self.remote, "main", self.P), (self.remote, "main", Q); m = store.migrate(src, dst, self.d / "M", NOW); self.assertTrue(m["identical"]); self.assertEqual(m["sha256Before"][store.LEDGER], store.sha(A / store.LEDGER)); j = json.loads((self.d / "M/migration.json").read_text()); self.assertEqual((j["records"], j["lastDigest"]), (1, r["digest"]))
        with self.assertRaises(SystemExit): store.migrate(src, dst, self.d / "M2", NOW)
        paper.receipt(make_list(), self.d / "M" / store.LEDGER, NOW, CTX); store.publish(*dst, self.d / "M", "2"); self.assertEqual(store.verify(*dst)["records"], 2); w = self.d / "w"; self.g("clone", "-q", self.remote, str(w)); (w / self.P / store.MOVED).write_text("{}"); self.g("add", ".", cwd=w); self.g("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "moved", cwd=w); self.g("push", "-q", cwd=w); paper.receipt(make_list(), A / store.LEDGER, NOW, CTX)
        with self.assertRaises(SystemExit): store.publish(*src, A, "x")

    def test_pins_catch_a_rewritten_history(self):
        A, B = self.d / "A", self.d / "B"; r = paper.register(A / store.LEDGER, {}, NOW); store.publish(self.remote, "main", self.P, A, "1", pins=[r["digest"]]); store.restore(self.remote, "main", self.P, B, [r["digest"]]); paper.register(self.d / "Z" / store.LEDGER, {"other": "1"}, NOW); self.g("push", "-qf", self.remote, "HEAD~0:refs/heads/fresh", cwd=self.d / "seed"); store.publish(self.remote, "fresh", self.P, self.d / "Z", "forged"); store.verify(self.remote, "fresh", self.P)      # 이력을 통째로 새로 쓰면 이력 검사만으로는 모른다
        for f in (lambda: store.verify(self.remote, "fresh", self.P, [r["digest"]]), lambda: store.restore(self.remote, "fresh", self.P, self.d / "Y", [r["digest"]]), lambda: store.publish(self.remote, "fresh", self.P, self.d / "Z", "x", pins=[r["digest"]])):
            with self.assertRaises(SystemExit): f()


class Scheduled(unittest.TestCase):
    """예약 실행기: 원격은 임시 git, 자료 수집은 가짜"""
    P = "a/paper"

    def setUp(self):
        Store.setUp(self); self.where = (self.remote, "main", self.P); paper.register(self.d / "S" / store.LEDGER, {}, datetime(2026, 12, 27, 5, tzinfo=UTC)); store.publish(*self.where, self.d / "S", "0"); self.calls = []

    def run_at(self, now, fails=(), **k):
        fails = list(fails); t = Monthly("test_preview_changes_no_ledger"); t.d, t.lst = self.d / "m", make_list()

        def record(mode, work, folder, month, _, where, sector, publish, pins):
            self.calls.append(mode); f = fails.pop(0) if fails else None; return t.go(mode, now, f, folder, where, work, pins)
        return scheduled.run(self.d / "work", self.where, clock=lambda: now, sleep=lambda s: None, record=record, **k)

    def status(self):
        store.restore(*self.where, self.d / f"chk{len(self.calls)}"); return json.loads((self.d / f"chk{len(self.calls)}/status/202612.json").read_text())

    def test_nothing_happens_outside_the_window(self):
        for now in (datetime(2026, 12, 31, 21, 29, tzinfo=UTC), datetime(2027, 1, 4, 13, 30, tzinfo=UTC)):
            self.assertEqual(self.run_at(now)["result"], "NOT_DUE")
        self.assertEqual(self.calls, []); self.assertEqual(self.run_at(datetime(2027, 1, 4, 14, tzinfo=UTC))["window"], ["2027-01-29T21:30:00Z", "2027-02-01T13:30:00Z"])

    def test_failure_is_retried_then_recorded_once(self):
        r = self.run_at(NOW, ["facts", "facts"]); self.assertEqual((r["result"], r["ledgerSaved"], len(r["attempts"])), ("NOT_RECORDED", False, 2)); self.assertEqual(self.status()["attempts"][0]["failedStep"], "facts")
        r = self.run_at(datetime(2027, 1, 1, 2, tzinfo=UTC), ["facts"]); self.assertEqual((r["result"], r["ledgerSaved"], [a["result"] for a in r["attempts"]]), ("RECORDED", True, ["FAILED"] * 3 + ["RECORDED"]), r); s = self.status(); self.assertEqual((len(s["selection"]["REPLICA"]["top20"]), len(s["selection"]["COMPANY"]["top20"]), s["coveragePct"], s["siteCurrent"]), (20, 20, 95.2, True)); n = len(self.calls)
        self.assertEqual(self.run_at(datetime(2027, 1, 2, 2, tzinfo=UTC))["result"], "ALREADY_RECORDED"); self.assertEqual(len(self.calls), n); self.assertEqual(store.verify(*self.where)["records"], 2)

    def test_receipt_survives_a_later_step_failing(self):
        r = self.run_at(NOW, ["daily"], tries=1); self.assertEqual((r["result"], r["ledgerSaved"], r["siteCurrent"], r["attempts"][0]["result"]), ("RECORDED", True, False, "RECORDED_SITE_STALE")); r = self.run_at(NOW); self.assertEqual((self.calls, r["siteCurrent"]), (["record", "evaluate"], True), r); self.assertEqual(store.verify(*self.where)["records"], 2)

    def test_two_runs_at_once_store_one_receipt(self):
        A, B = self.d / "A", self.d / "B"
        for x in (A, B):
            store.restore(*self.where, x); paper.receipt(make_list(), x / store.LEDGER, NOW if x == A else datetime(2026, 12, 31, 22, 1, tzinfo=UTC), CTX)
        store.publish(*self.where, A, "a")
        with self.assertRaises(SystemExit): store.publish(*self.where, B, "b")
        self.assertEqual(store.verify(*self.where)["records"], 2)

    def test_rehearsal_checks_everything_but_adds_no_record(self):
        def record(mode, work, folder, month, _, where, sector, publish, pins):
            t = Monthly("test_preview_changes_no_ledger"); t.d, t.lst = self.d / "m", make_list(202612, "2026-12-24"); self.assertEqual((mode, publish), ("preview", False)); return t.go(mode, datetime(2026, 12, 27, 5, tzinfo=UTC), None, folder, where, work)
        r = scheduled.rehearse(self.d / "w", self.where, record=record); self.assertEqual((r["result"], r["ledgerRecords"], r["stored"]["changed"]), ("OK", 1, True)); self.assertEqual(store.verify(*self.where)["records"], 1); store.restore(*self.where, self.d / "c"); self.assertTrue((self.d / "c/status/rehearsal.json").exists())

    def test_unreachable_store_is_reported(self):
        self.where = (f"file://{self.d}/none.git", "main", self.P); r = self.run_at(NOW); self.assertEqual((r["result"], len(r["attempts"])), ("STATUS_NOT_SAVED", 2))
        for res, code in (("STATUS_NOT_SAVED", 1), ("NOT_RECORDED", 1), ("NOT_DUE", 0), ("ALREADY_RECORDED", 0), ("RECORDED", 0), ("BLOCKED_LOW_COVERAGE", 7)):
            with mock.patch.object(scheduled, "run", return_value=dict(result=res)), contextlib.redirect_stdout(io.StringIO()): self.assertEqual(scheduled.main([]), code)


class Monthly(unittest.TestCase):
    """네트워크 단계만 가짜로 바꾸고 실행기 전체를 돌린다"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.d = Path(self.tmp.name); self.lst = make_list()

    def go(self, mode="record", now=NOW, fail=None, folder=None, remote=None, work=None, pins=()):
        def rank(argv):
            o = Path(argv[argv.index("--out") + 1]); m = self.lst["signalMonth"]; (o / f"list_{m}.json").write_text(json.dumps(self.lst)); pd.DataFrame(dict(rank=range(1, 21), excluded=None, signals=12, price=1.), pd.Index(list(T20), name="ticker")).to_csv(o / f"ranking_{m}.csv", encoding="utf-8-sig")
        def daily(ledger, out, extra=()): prices("2026-12-28", str(paper.closed_through(now))).to_pickle(out); return dict(failed={"C": "HTTP_429"} if fail == "daily" else {})
        ev = dict(checkedAt="x", failed={}, companies={t: dict(events=[], sicDescription="Software") for t in T20})
        with mock.patch.object(collect, "prices", return_value={"A": "SERVED"}), mock.patch.object(monthly, "facts", side_effect=SystemExit("SEC 접근 불가") if fail == "facts" else lambda *a: {}), mock.patch.object(run_month, "main", side_effect=rank), mock.patch.object(events, "collect_events", return_value=ev), mock.patch.object(collect, "daily", side_effect=daily), mock.patch.object(pd, "read_parquet", side_effect=pd.read_pickle), contextlib.redirect_stderr(io.StringIO()):
            return monthly.run(mode, work or self.d / "work", folder or self.d / "store", None, now, remote, pins=pins)

    def test_record_then_refuse_a_second_one(self):
        L = self.go(); self.assertEqual(L["result"], "RECORDED", L); s = self.d / "store"; self.assertTrue((s / "runs/202612/ranking.csv.gz").exists()); p = json.loads((s / "site/latest.json").read_text()); self.assertEqual((p["recordState"], len(p["candidates"])), ("RECORDED", 20)); self.assertEqual(self.go()["result"], "FAILED"); self.assertEqual(len(paper.read(s / store.LEDGER)), 1)
        e = self.go("evaluate", datetime(2027, 1, 8, 22, tzinfo=UTC)); self.assertEqual(e["result"], "OK", e); q = json.loads((s / "site/latest.json").read_text())["paper"]["evaluation"]; self.assertEqual((q["asOf"], q["books"]["NEW_QUANT_TOP5"]["phases"]["0"]["returnPct"]), ("2027-01-08", -.25))

    def test_failures_are_failures_and_leave_no_receipt(self):
        for f in ("facts", ):
            L = self.go(fail=f); self.assertEqual((L["result"], L["steps"][-1]["status"]), ("FAILED", "FAILED")); self.assertFalse((self.d / "store" / store.LEDGER).exists())
        self.lst["lists"]["top5"] = self.lst["lists"]["top5"][::-1]; L = self.go(); self.assertEqual((L["result"], L["steps"][-1]["step"]), ("FAILED", "check")); self.assertFalse((self.d / "store" / store.LEDGER).exists())

    def test_outside_the_window_nothing_is_recorded(self):
        L = self.go(now=datetime(2027, 1, 4, 14, tzinfo=UTC)); self.assertEqual(L["result"], "FAILED"); self.assertIn("기록 가능 시각이 아니다", L["error"])
        with mock.patch.object(monthly, "run", return_value=L), contextlib.redirect_stdout(io.StringIO()): self.assertEqual(monthly.main(["record", "--local-only"]), 1)

    def test_blocked_month_is_recorded_without_names_and_exits_nonzero(self):
        self.lst.update(status="BLOCKED_LOW_COVERAGE", lists={}, companyBasisLists={}); L = self.go(); self.assertEqual(L["result"], "BLOCKED_LOW_COVERAGE", L); r = paper.read(self.d / "store" / store.LEDGER)[0]; self.assertEqual((r["holdings"], r["unresolved"]), (None, "LOW_COVERAGE")); self.assertEqual(json.loads((self.d / "store/site/latest.json").read_text())["candidates"], [])
        with mock.patch.object(monthly, "run", return_value=L), contextlib.redirect_stdout(io.StringIO()): self.assertEqual(monthly.main(["record", "--local-only"]), 7)

    def test_the_yearly_sector_file_is_fixed_once_final(self):
        self.lst = make_list(202702, "2027-02-26"); now = datetime(2027, 2, 26, 22, tzinfo=UTC); d = self.d / "store/runs/202701"; d.mkdir(parents=True); used = []

        def classify(script, *a): used.append(script); Path(a[a.index("--out") + 1]).write_text("new")
        with mock.patch.object(monthly, "py", side_effect=classify), mock.patch.object(collect, "french"):
            (d / "sector_2027.provisional.csv").write_text("old"); L = self.go(now=now); self.assertEqual((L["result"], used), ("RECORDED", ["sector.py"]), L); shutil.rmtree(self.d / "store"); d.mkdir(parents=True); (d / "sector_2027.csv").write_text("fixed"); L = self.go(now=now); self.assertEqual((L["result"], len(used)), ("RECORDED", 1), L); self.assertEqual((self.d / "store/runs/202702/sector_2027.csv").read_text(), "fixed")

    def test_a_transient_price_error_is_not_treated_as_a_delisted_name(self):
        with mock.patch.object(collect, "prices", return_value={"A": "SERVED", "B": "HTTP_429"}): L = monthly.run("preview", self.d / "w", self.d / "s", None, datetime(2026, 12, 27, 5, tzinfo=UTC))
        self.assertEqual((L["result"], L["steps"][-1]["step"]), ("FAILED", "prices")); self.assertIn("HTTP_429", L["error"])

    def test_preview_changes_no_ledger(self):
        self.lst = make_list(202612, "2026-12-24"); L = self.go("preview", datetime(2026, 12, 27, 5, tzinfo=UTC)); self.assertEqual(L["result"], "OK", L); self.assertFalse((self.d / "store").exists()); self.assertEqual(json.loads((self.d / "work/site/latest.json").read_text())["recordState"], "PREVIEW_NOT_RECORDED")


class Site(unittest.TestCase):
    def payload(self, lst=None, ext=None, companies=None):
        with tempfile.TemporaryDirectory() as d: return site_payload.build(lst or make_list(), f"{d}/l", events=dict(companies=companies if companies is not None else {t: dict(events=[], sicDescription="Software") for t in T20}, checkedAt="x", failed={}), prev=json.loads((OPS / "data/previous_list_20261224.json").read_text()), ext=ext)

    def test_required_fields_and_no_order_language(self):
        p = self.payload(); c = p["candidates"][0]; self.assertTrue(p["approximate"]); self.assertEqual(p["changes"]["against"]["kind"], "OLD_APPROXIMATION"); self.assertEqual(p["paper"]["aiEdge01"], "CANDIDATE_AWAITING_USER_APPROVAL"); self.assertEqual(c["filings"]["quarterFiled"], "2026-11-05"); self.assertEqual(c["dataConfidence"], dict(passed=6, total=6, failed=[])); self.assertEqual(len(c["missingSignals"]), 1)
        with self.assertRaises(SystemExit): site_payload.scan(dict(a=[dict(weight=1)]))

    def test_share_denominator_and_new_results_are_warned(self):
        x = make_list(); x["lists"]["top20"][2].update(shareBasisConflict=dict(kind="FOREIGN_REGISTERED_SHARES", usedShares=22., companyShares=100., companySharesAsOf="2025-12-31"), companyBasis=dict(score=53., rank=25)); e = dict(filed="2026-12-09", form="8-K", items=["2.02"], label="실적 발표", level="RESULTS")
        c = self.payload(x, companies={"C": dict(events=[e], sicDescription="s")})["candidates"]; w = {q["code"]: q for q in c[2]["warnings"]}; self.assertEqual(w["SHARE_DENOMINATOR"]["level"], "HIGH"); self.assertIn("25위", w["SHARE_DENOMINATOR"]["text"]); self.assertIn("NEWER_RESULTS", w); self.assertIn("EVENTS_UNCHECKED", {q["code"] for q in c[0]["warnings"]})

    def test_unvalidated_research_cannot_touch_the_score(self):
        with tempfile.TemporaryDirectory() as d:
            e = dict(id="EXPECTATIONS-01", title="t", status="CANDIDATE", asOf="2027-01-05", affectsScore=True, items=[]); Path(d, "e.json").write_text(json.dumps(e))
            with self.assertRaises(SystemExit): self.payload(ext=d)
            Path(d, "e.json").write_text(json.dumps({**e, "affectsScore": False})); a, b = self.payload(ext=d), self.payload(); self.assertEqual([c["score"] for c in a["candidates"]], [c["score"] for c in b["candidates"]]); self.assertEqual((a["extensions"][0]["status"], b["extensions"][0]["status"]), ("CANDIDATE", "NOT_CONNECTED"))

    def test_events_only_after_the_filing_used(self):
        f = dict(filingDate=["2026-12-26", "2026-12-09", "2026-09-22", "2026-12-10"], form=["8-K", "8-K", "10-Q", "4"], items=["4.02,9.01", "2.02,9.01", "", ""], accessionNumber=["0-1", "0-2", "0-3", "0-4"], primaryDocument=["a", "b", "c", "d"], reportDate=["", "", "", ""]); e = events.parse(dict(cik="1", filings=dict(recent=f)), "2026-09-22", "2026-12-24")
        self.assertEqual([(x["level"], x["afterAsOf"]) for x in e["events"]], [("HIGH", True), ("RESULTS", False)])


class ShareBasis(unittest.TestCase):
    def test_annual_filer_uses_its_latest_company_count(self):
        F = firm([fact("CommonStockSharesOutstanding", None, "2025-12-31", 385417665, "2026-02-25", "20-F")], "2026-12-24"); px = FakePx(); self.assertTrue(np.isnan(SG.shares(F, px, "T", 202612, None))); self.assertEqual(run_month.company_shares(F, px, "T", 202612, ts("2026-12-24")), (385417665., ts("2025-12-31"))); self.assertTrue(np.isnan(run_month.company_shares(F, px, "T", 202812, ts("2028-12-24"))[0]))

    def test_checked_in_comparison_keeps_both_paths(self):
        s = json.loads((OPS.parent / "results/denominator-summary.json").read_text()); self.assertEqual((s["top5"]["out"], s["top5"]["into"]), (["ASML"], ["CRUS"])); n = pd.read_csv(OPS.parent / "results/denominator-names.csv").set_index("ticker").loc["ASML"]; self.assertEqual((n.shares_replica, n.shares_company), (87734002, 385417665)); self.assertGreater(n.score, 66); self.assertLess(n.co_score, 54)

    def test_comparison_table_reports_moves(self):
        d = pd.DataFrame(dict(name="x", sector="BusEq", basis_kind=None, shares_replica=np.nan, shares_company=np.nan, shares_company_asof=None, near_mcap_cut=False, signals=12, co_signals=12, score=np.arange(30, 0, -1.), rank=np.arange(1, 31.)), [f"S{i}" for i in range(30)]); d["co_score"] = d.score; d["co_rank"] = d["rank"]; d.loc["S2", ["co_score", "co_rank"]] = [5.5, 25]; d.loc["S3":"S24", "co_rank"] -= 1
        for f in compare_basis.CAP:
            for p in ("raw_", "co_raw_", "pct_", "co_pct_"): d[p + f] = 1.
        self.assertEqual(compare_basis.tables(d)[2]["top5"], dict(replica=["S0", "S1", "S2", "S3", "S4"], company=["S0", "S1", "S3", "S4", "S5"], out=["S2"], into=["S5"]))


class Collection(unittest.TestCase):
    def test_absent_key_is_reported_and_never_called(self):
        with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": ""}), mock.patch("subprocess.run") as run:
            self.assertEqual(collect.finnhub_gap(".", "x", ["A"], "2026-12-24"), "KEY_NOT_INJECTED"); run.assert_not_called()

    def test_key_value_is_never_printed_or_passed_as_argument(self):
        with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": "SECRETVALUE"}), mock.patch.object(collect, "sec_reachable", return_value=(False, "HTTP_403")), mock.patch("subprocess.run") as run:
            run.return_value.returncode = 0; b = io.StringIO()
            with contextlib.redirect_stdout(b): collect.main(["check"])
            collect.finnhub_gap(".", "x", ["A"], "2026-12-24"); self.assertNotIn("SECRETVALUE", b.getvalue()); self.assertNotIn("SECRETVALUE", " ".join(run.call_args[0][0]))

    def test_repair_comparison_separates_outcomes(self):
        S = {a: dict(ticker=a, form="10-K", periodEnd="x", statements=dict(bs=[dict(concept="us-gaap_Assets", value=10), dict(concept="us-gaap_LiabilitiesAndStockholdersEquity", value=10)])) for a in ("1", "2", "3")}
        got = [dict(accession="1", statements=dict(bs=[dict(concept="us-gaap_Assets", value=10), dict(concept="us-gaap_LiabilitiesAndStockholdersEquity", value=10)])), dict(accession="2", statements=dict(bs=[]))]; c = repair.compare(got, S)
        self.assertEqual(c.status.tolist(), ["RESTORED", "RETURNED_WITHOUT_BALANCE_SHEET", "NOT_RETURNED"]); self.assertTrue(c.assetsEqualLiabilitiesAndEquity[0])

    def test_supplement_balances(self):
        n = 0
        for r in repair.supplement().values():
            b = {e["concept"]: e["value"] for e in r["statements"]["bs"]}
            if "us-gaap_LiabilitiesAndStockholdersEquity" in b: self.assertLessEqual(abs(b["us-gaap_Assets"] - b["us-gaap_LiabilitiesAndStockholdersEquity"]), max(1, 1e-6 * abs(b["us-gaap_Assets"]))); n += 1
        self.assertGreater(n, 1200)


if __name__ == "__main__":
    unittest.main()
